"""M7.3: unified academic calendar, ICS export and subscription feeds."""

import uuid
from datetime import UTC, date, datetime, timedelta

import icalendar
import pytest
from sqlalchemy import func, select, text, update

from app.db.session import session_factory, set_db_context
from app.models import CalendarFeed, Institution
from tests.test_announcements import post as announce
from tests.test_coursework import make as assignment

MONDAY = datetime(2027, 1, 4, tzinfo=UTC)
RANGE = "start=2027-01-04&end=2027-01-11"


def at(day: int, hour: float) -> str:
    return (MONDAY + timedelta(days=day, hours=hour)).isoformat()


def fa_id(admin, subject_id) -> str:
    return next(x["id"] for x in admin.get("/api/academic/faculty-assignments").json() if x["subject"]["id"] == subject_id)


def schedule(admin, subject_id, start, end) -> dict:
    r = admin.post("/api/academic/timetable/sessions", {"faculty_assignment_id": fa_id(admin, subject_id), "start_at": start, "end_at": end})
    assert r.status_code == 201, r.text
    return r.json()


def cal(actor, query=RANGE, status=200):
    r = actor.get(f"/api/calendar/events?{query}")
    assert r.status_code == status, r.text
    return r.json()


def uids(actor, query=RANGE) -> set[str]:
    return {e["uid"] for e in cal(actor, query)["events"]}


def around_now() -> str:
    today = datetime.now(UTC).date()
    return f"start={today - timedelta(days=2)}&end={today + timedelta(days=10)}"


def _set_timezone(institution, tz: str) -> None:
    with session_factory()() as db:
        db.execute(update(Institution).where(Institution.id == institution.id).values(timezone=tz))
        db.commit()


@pytest.fixture
def plan(teaching):
    admin = teaching["admin"]
    return {
        "cs101": schedule(admin, teaching["cs101"]["id"], at(0, 9), at(0, 10)),
        "cs102": schedule(admin, teaching["cs102"]["id"], at(1, 9), at(1, 10)),
        "h101_admin": teaching["other_admin"],
    }


@pytest.fixture
def dated(teaching):
    """Deadline and announcements around today."""
    return {
        "deadline": assignment(teaching["faculty"], teaching["cs101"]["id"], title="Recursion drill"),
        "important": announce(teaching["admin"], audience="institution", priority="important", title="Exams start Monday"),
        "normal": announce(teaching["admin"], audience="institution", title="Library hours"),
        "cs102_urgent": announce(teaching["faculty2"], audience="subject", subject_id=teaching["cs102"]["id"], priority="urgent", title="CS102 room"),
    }


# ---- Visibility by role ---------------------------------------------------------------


def test_student_view(teaching, plan, dated):
    events = cal(teaching["student"])["events"]
    assert [(e["kind"], e["source_id"]) for e in events] == [("class", plan["cs101"]["id"]), ("class", plan["cs102"]["id"])]
    c = events[0]
    assert c["uid"] == f"class-{plan['cs101']['id']}@opencampus" and c["title"] == "CS101 · " + teaching["cs101"]["name"]
    assert c["starts_at"] == "2027-01-04T09:00:00Z" and c["status"] == "scheduled" and c["link"] == "/timetable"
    now = {(e["kind"], e["source_id"]) for e in cal(teaching["student"], around_now())["events"]}
    assert ("deadline", dated["deadline"]["id"]) in now
    assert ("announcement", dated["important"]["id"]) in now
    assert ("announcement", dated["normal"]["id"]) not in now  # only important/urgent are dated items
    assert ("announcement", dated["cs102_urgent"]["id"]) in now  # subject audience includes the course's students
    # Not enrolled: only the institution-wide announcement.
    assert [e["source_id"] for e in cal(teaching["student2"], around_now())["events"]] == [dated["important"]["id"]]
    assert ("announcement", dated["cs102_urgent"]["id"]) not in {(e["kind"], e["source_id"]) for e in cal(teaching["faculty"], around_now())["events"]}
    assert cal(teaching["student2"])["events"] == []


def test_faculty_view(teaching, plan, dated):
    mine = {(e["kind"], e["source_id"]) for e in cal(teaching["faculty"])["events"] + cal(teaching["faculty"], around_now())["events"]}
    assert ("class", plan["cs101"]["id"]) in mine and ("class", plan["cs102"]["id"]) not in mine
    assert ("deadline", dated["deadline"]["id"]) in mine
    other = {(e["kind"], e["source_id"]) for e in cal(teaching["faculty2"], around_now())["events"]}
    assert ("deadline", dated["deadline"]["id"]) not in other and ("announcement", dated["cs102_urgent"]["id"]) in other


def test_admin_institution_view(teaching, plan, dated):
    out = cal(teaching["admin"], RANGE + "&scope=institution")
    assert out["scope"] == "institution" and {e["source_id"] for e in out["events"]} == {plan["cs101"]["id"], plan["cs102"]["id"]}
    r = teaching["student"].get(f"/api/calendar/events?{RANGE}&scope=institution")
    assert r.status_code == 403 and r.json()["code"] == "insufficient_role"
    assert teaching["faculty"].get(f"/api/calendar/events?{RANGE}&scope=institution").status_code == 403
    assert cal(teaching["student"])["scope"] == "personal"


def test_drafts_and_unavailable_work_hidden(teaching):
    assignment(teaching["faculty"], teaching["cs101"]["id"], publish=False, title="Draft")
    later = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    assignment(teaching["faculty"], teaching["cs101"]["id"], title="Not yet open", available_from=later, due_at=(datetime.now(UTC) + timedelta(days=5)).isoformat())
    assert [e for e in cal(teaching["student"], around_now())["events"] if e["kind"] == "deadline"] == []
    assert len([e for e in cal(teaching["faculty"], around_now())["events"] if e["kind"] == "deadline"]) == 1  # faculty see the published one


# ---- Filters --------------------------------------------------------------------------


def test_date_range_filter(teaching, plan):
    assert uids(teaching["student"], "start=2027-01-05&end=2027-01-06") == {f"class-{plan['cs102']['id']}@opencampus"}
    assert uids(teaching["student"], "start=2027-01-06&end=2027-01-20") == set()
    assert uids(teaching["student"], "start=2027-01-04&end=2027-01-05") == {f"class-{plan['cs101']['id']}@opencampus"}


def test_kind_subject_and_course_filters(teaching, plan, dated):
    q = around_now()
    assert {e["kind"] for e in cal(teaching["student"], q + "&kinds=deadline")["events"]} == {"deadline"}
    assert {e["kind"] for e in cal(teaching["student"], q + "&kinds=announcement,deadline")["events"]} == {"announcement", "deadline"}
    assert [e["source_id"] for e in cal(teaching["student"], f"{RANGE}&subject_id={teaching['cs102']['id']}")["events"]] == [plan["cs102"]["id"]]
    by_course = cal(teaching["student"], f"{q}&course_id={teaching['course']['id']}")["events"]
    assert {e["source_id"] for e in by_course} == {dated["deadline"]["id"], dated["cs102_urgent"]["id"]}  # institution-wide notices have no course
    assert cal(teaching["student"], f"{RANGE}&course_id={uuid.uuid4()}")["events"] == []


@pytest.mark.parametrize("query,code", [
    ("start=2027-01-10&end=2027-01-10", "invalid_range"),
    ("start=2027-01-10&end=2027-01-01", "invalid_range"),
    ("start=2027-01-01&end=2028-06-01", "range_too_long"),
    ("start=2027-01-01&end=2027-01-10&kinds=party", "invalid_kinds"),
    ("start=2027-01-01&end=2027-01-10&scope=everyone", "invalid_scope"),
])
def test_invalid_queries(teaching, query, code):
    r = teaching["student"].get(f"/api/calendar/events?{query}")
    assert r.status_code == 422 and r.json()["code"] == code


# ---- Timezones -------------------------------------------------------------------------


def test_timezone_boundaries(teaching):
    _set_timezone(teaching["aldermoor"], "Asia/Kolkata")  # UTC+05:30
    admin = teaching["admin"]
    inside = schedule(admin, teaching["cs101"]["id"], "2027-01-03T19:00:00Z", "2027-01-03T20:00:00Z")  # 00:30 IST on the 4th
    outside = schedule(admin, teaching["cs101"]["id"], "2027-01-03T17:00:00Z", "2027-01-03T18:00:00Z")  # 23:30 IST on the 3rd
    out = cal(teaching["student"], "start=2027-01-04&end=2027-01-05")
    assert out["timezone"] == "Asia/Kolkata"
    assert [e["source_id"] for e in out["events"]] == [inside["id"]]
    assert out["events"][0]["local_date"] == "2027-01-04" and out["events"][0]["starts_at"] == "2027-01-03T19:00:00Z"
    assert [e["source_id"] for e in cal(teaching["student"], "start=2027-01-03&end=2027-01-04")["events"]] == [outside["id"]]
    body = teaching["student"].get("/api/calendar/export.ics?start=2027-01-04&end=2027-01-05").text
    assert "X-WR-TIMEZONE:Asia/Kolkata" in body and "DTSTART:20270103T190000Z" in body


def test_dst_window(teaching):
    _set_timezone(teaching["aldermoor"], "Europe/London")  # BST starts 2027-03-28
    s = schedule(teaching["admin"], teaching["cs101"]["id"], "2027-03-28T23:30:00Z", "2027-03-29T00:30:00Z")  # 00:30 BST on the 29th
    assert [e["source_id"] for e in cal(teaching["student"], "start=2027-03-29&end=2027-03-30")["events"]] == [s["id"]]
    assert cal(teaching["student"], "start=2027-03-28&end=2027-03-29")["events"] == []


# ---- Deduplication & updates ------------------------------------------------------------


def test_no_duplicates(teaching, plan, dated):
    for actor in (teaching["student"], teaching["faculty"], teaching["admin"]):
        events = cal(actor)["events"] + cal(actor, around_now())["events"]
        ids = [e["uid"] for e in cal(actor, "start=2027-01-01&end=2027-01-31")["events"]]
        assert len(ids) == len(set(ids))
        assert len({e["uid"] for e in events}) == len({(e["kind"], e["source_id"]) for e in events})
    # A session spanning the range boundary is listed once in each overlapping range.
    s = schedule(teaching["admin"], teaching["cs101"]["id"], at(2, 23), at(3, 1))
    assert [e["source_id"] for e in cal(teaching["student"], "start=2027-01-06&end=2027-01-08")["events"]].count(s["id"]) == 1


def test_cancelled_and_updated_sessions(teaching, plan):
    admin = teaching["admin"]
    sid = plan["cs101"]["id"]
    with session_factory()() as db:  # SEQUENCE has 1 s resolution; make the original version older than the edit
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        db.execute(text("UPDATE class_sessions SET updated_at = updated_at - interval '1 minute' WHERE id = :id"), {"id": sid})
        db.commit()
    first = teaching["student"].get(f"/api/calendar/export.ics?{RANGE}").text
    admin.patch(f"/api/academic/timetable/sessions/{sid}", {"start_at": at(0, 11), "end_at": at(0, 12)})
    admin.post(f"/api/academic/timetable/sessions/{sid}/cancel")
    [e] = [e for e in cal(teaching["student"])["events"] if e["source_id"] == sid]
    assert e["status"] == "cancelled" and e["starts_at"] == "2027-01-04T11:00:00Z"
    second = teaching["student"].get(f"/api/calendar/export.ics?{RANGE}").text

    def vevent(body):
        return next(c for c in icalendar.Calendar.from_ical(body).walk("VEVENT") if str(c["UID"]) == f"class-{sid}@opencampus")

    a, b = vevent(first), vevent(second)
    assert int(b["SEQUENCE"]) > int(a["SEQUENCE"])  # clients replace, not duplicate
    assert str(a["STATUS"]) == "CONFIRMED" and str(b["STATUS"]) == "CANCELLED"


# ---- ICS export --------------------------------------------------------------------------


def test_ics_export_is_valid(teaching, plan, dated):
    admin = teaching["admin"]
    tricky = assignment(teaching["faculty"], teaching["cs101"]["id"], title="Lab 3; trees, graphs \\ more")
    r = teaching["student"].get(f"/api/calendar/export.ics?{around_now()}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert r.headers["content-disposition"].startswith('attachment; filename="opencampus-') and r.headers["cache-control"] == "no-store"
    body = r.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    assert "\n" not in body.replace("\r\n", "")
    parsed = icalendar.Calendar.from_ical(body)
    assert str(parsed["VERSION"]) == "2.0" and str(parsed["X-WR-TIMEZONE"]) == "UTC"
    events = {str(e["UID"]): e for e in parsed.walk("VEVENT")}
    deadline = events[f"deadline-{tricky['id']}@opencampus"]
    assert str(deadline["SUMMARY"]) == "Due: Lab 3; trees, graphs \\ more"  # escaping round-trips
    assert deadline["DTSTART"].dt.tzinfo is not None and deadline["DTSTART"].dt.utcoffset() == timedelta(0)
    notice = events[f"announcement-{dated['important']['id']}@opencampus"]
    assert isinstance(notice["DTSTART"].dt, date) and not isinstance(notice["DTSTART"].dt, datetime)  # all-day
    assert all("DTSTAMP" in e and "SEQUENCE" in e for e in events.values())
    # Stable UIDs across exports.
    again = icalendar.Calendar.from_ical(teaching["student"].get(f"/api/calendar/export.ics?{around_now()}").text)
    assert {str(e["UID"]) for e in again.walk("VEVENT")} == set(events)
    # Export applies the same visibility as the JSON API.
    other = teaching["student2"].get(f"/api/calendar/export.ics?{around_now()}").text
    assert f"deadline-{tricky['id']}" not in other and "class-" not in other
    assert admin.get(f"/api/calendar/export.ics?{RANGE}&scope=institution").text.count("BEGIN:VEVENT") == 2
    assert teaching["student"].get("/api/calendar/export.ics?start=2027-01-02&end=2027-01-01").status_code == 422


def test_export_requires_authentication(client):
    for path in ("/api/calendar/events", "/api/calendar/export.ics", "/api/calendar/feed"):
        assert client.get(path).status_code == 401


# ---- Subscription feeds --------------------------------------------------------------------


def feed_path(actor) -> dict:
    r = actor.post("/api/calendar/feed")
    assert r.status_code == 201, r.text
    return r.json()


def test_feed_token_lifecycle(teaching, plan, client):
    student = teaching["student"]
    assert student.get("/api/calendar/feed").json()["active"] is False
    created = feed_path(student)
    token = created["token"]
    assert token.startswith("ocf_") and len(token) >= 40 and created["path"] == f"/api/calendar/feed/{token}.ics"
    assert str(student.user.id) not in token and str(student.membership_id) not in token
    status = student.get("/api/calendar/feed").json()
    assert status["active"] and status["hint"] == token[-4:] and "token" not in status
    r = client.get(created["path"])  # no session, no cookies
    assert r.status_code == 200 and r.headers["cache-control"].startswith("private") and r.headers["referrer-policy"] == "no-referrer"
    assert "BEGIN:VCALENDAR" in r.text
    assert student.get("/api/calendar/feed").json()["last_used_at"] is not None
    # Rotation revokes the old token.
    rotated = feed_path(student)
    assert rotated["token"] != token
    assert client.get(created["path"]).status_code == 404
    assert client.get(rotated["path"]).status_code == 200
    # Revocation.
    assert student.delete("/api/calendar/feed").json()["active"] is False
    assert client.get(rotated["path"]).status_code == 404
    assert student.get("/api/calendar/feed").json()["active"] is False


def test_feed_tokens_are_hashed_and_unguessable(teaching, client):
    token = feed_path(teaching["student"])["token"]
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id, user_id=teaching["student"].user.id)
        [row] = db.scalars(select(CalendarFeed)).all()
        assert row.token_hash != token and len(row.token_hash) == 64 and token not in str(vars(row))
    for bad in ("ocf_" + "A" * 43, token[:-1] + ("B" if token[-1] != "B" else "C"), str(teaching["student"].user.id), "x"):
        r = client.get(f"/api/calendar/feed/{bad}.ics")
        assert r.status_code == 404 and r.json()["code"] == "feed_not_found"


def test_feed_respects_owner_permissions(teaching, plan, client):
    path = feed_path(teaching["student"])["path"]
    other = feed_path(teaching["student2"])["path"]
    assert f"UID:class-{plan['cs101']['id']}@opencampus" in client.get(path).text  # within the -30/+180 day window
    assert "class-" not in client.get(other).text  # student2 is not enrolled
    # Suspension takes effect immediately.
    teaching["admin"].patch(f"/api/admin/members/{teaching['student'].membership_id}", {"status": "suspended"})
    assert client.get(path).status_code == 404


def test_feed_content_matches_window(teaching, client):
    soon = assignment(teaching["faculty"], teaching["cs101"]["id"], title="Feed me")
    path = feed_path(teaching["student"])["path"]
    body = client.get(path).text
    assert f"UID:deadline-{soon['id']}@opencampus" in body
    assert f"deadline-{soon['id']}" not in client.get(feed_path(teaching["student2"])["path"]).text


def test_feed_isolation(teaching, client):
    feed_path(teaching["student"])
    feed_path(teaching["other_student"])
    with session_factory()() as db:  # another member cannot read someone else's feed row
        set_db_context(db, tenant_id=teaching["aldermoor"].id, user_id=teaching["student2"].user.id)
        assert db.scalar(select(func.count()).select_from(CalendarFeed)) == 0
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["halvard"].id, user_id=teaching["student"].user.id)
        assert db.scalar(select(func.count()).select_from(CalendarFeed)) == 0
    with session_factory()() as db:  # a wrong hash setting exposes nothing
        db.execute(text("SELECT set_config('app.feed_token_hash', :h, true)"), {"h": "0" * 64})
        assert db.scalar(select(func.count()).select_from(CalendarFeed)) == 0
    assert teaching["other_student"].get("/api/calendar/feed").json()["active"] is True
    assert teaching["student2"].get("/api/calendar/feed").json()["active"] is False


def test_cross_institution_isolation(teaching, plan):
    h = teaching["other_admin"]
    assert {e["source_id"] for e in cal(h, RANGE + "&scope=institution")["events"]}.isdisjoint({plan["cs101"]["id"], plan["cs102"]["id"]})
    assert cal(teaching["other_student"])["events"] == []
    r = teaching["other_student"].get(f"/api/calendar/events?{RANGE}&subject_id={teaching['cs101']['id']}")
    assert r.status_code == 200 and r.json()["events"] == []
