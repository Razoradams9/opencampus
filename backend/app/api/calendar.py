import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import AppSettings, CurrentTenant, DbSession
from app.calendar import feeds, ics
from app.calendar import service as cal
from app.core.errors import ApiError
from app.schemas.calendar import CalendarOut, FeedCreated, FeedStatus
from app.services.academic.timetable import institution_zone
from app.services.rate_limit import get_rate_limiter

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _query(start: date | None, end: date | None, kinds: str | None, subject_id, course_id, scope: str, tenant) -> cal.Query:
    zone = institution_zone(tenant.institution)
    today = datetime.now(zone).date()
    start = start or today.replace(day=1)
    end = end or (start + timedelta(days=42))
    wanted = tuple(k.strip() for k in kinds.split(",") if k.strip()) if kinds else cal.KINDS
    if not wanted or any(k not in cal.KINDS for k in wanted):
        raise ApiError(422, "invalid_kinds", f"kinds must be a comma-separated subset of {', '.join(cal.KINDS)}")
    if scope not in ("personal", "institution"):
        raise ApiError(422, "invalid_scope", "scope must be personal or institution")
    return cal.Query(start=start, end=end, kinds=wanted, subject_id=subject_id, course_id=course_id, scope=scope)  # type: ignore[arg-type]


@router.get("/events", response_model=CalendarOut)
def events(tenant: CurrentTenant, db: DbSession, start: date | None = None, end: date | None = None, kinds: str | None = None,
           subject_id: uuid.UUID | None = None, course_id: uuid.UUID | None = None, scope: str = "personal"):
    """Classes, deadlines and highlighted announcements visible to the caller.
    `start`/`end` are dates in the institution's timezone (end exclusive)."""
    return cal.events(db, tenant, _query(start, end, kinds, subject_id, course_id, scope, tenant))


@router.get("/export.ics", response_class=Response)
def export(tenant: CurrentTenant, db: DbSession, settings: AppSettings, start: date | None = None, end: date | None = None, kinds: str | None = None,
           subject_id: uuid.UUID | None = None, course_id: uuid.UUID | None = None, scope: str = "personal"):
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_calendar_export, f"{tenant.institution_id}:{tenant.user.id}"))
    out = cal.events(db, tenant, _query(start, end, kinds, subject_id, course_id, scope, tenant))
    body = ics.render(out.events, name=f"OpenCampus · {tenant.institution.name}", timezone=out.timezone, origin=settings.frontend_url)
    filename = f"opencampus-{out.range_start:%Y%m%d}-{out.range_end:%Y%m%d}.ics"
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


@router.get("/feed", response_model=FeedStatus)
def feed_status(tenant: CurrentTenant, db: DbSession):
    return feeds.status(db, tenant)


@router.post("/feed", response_model=FeedCreated, status_code=201)
def feed_rotate(tenant: CurrentTenant, db: DbSession, settings: AppSettings):
    """Create a subscription token (revoking any previous one). The token is returned once."""
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_calendar_token, f"{tenant.institution_id}:{tenant.user.id}"))
    return feeds.rotate(db, tenant)


@router.delete("/feed", response_model=FeedStatus)
def feed_revoke(tenant: CurrentTenant, db: DbSession):
    return feeds.revoke(db, tenant)


@router.get("/feed/{token}.ics", response_class=Response, include_in_schema=False)
def feed(token: str, db: DbSession, settings: AppSettings, kinds: str | None = Query(None, max_length=60)):
    """Public, read-only subscription feed. The token is the only credential;
    unknown, revoked or orphaned tokens all return the same 404."""
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_calendar_feed, f"feed:{feeds.hash_token(token)}"))
    tenant = feeds.resolve(db, token)
    if tenant is None:
        raise ApiError(404, "feed_not_found", "Calendar feed not found")
    start, end = cal.default_feed_range(institution_zone(tenant.institution))
    out = cal.events(db, tenant, _query(start, end, kinds, None, None, "personal", tenant))
    db.commit()  # last_used_at
    body = ics.render(out.events, name=f"OpenCampus · {tenant.institution.name}", timezone=out.timezone, origin=settings.frontend_url)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=900", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"})
