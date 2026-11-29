"""Minimal RFC 5545 writer for calendar exports and feeds.

- Timed events are written in UTC (`...Z`), which every client converts to
  the viewer's zone; X-WR-TIMEZONE names the institution's zone for clients
  that display it. All-day announcements use VALUE=DATE (local date).
- UID is stable per source record, so re-importing or re-fetching updates
  an event instead of duplicating it.
- SEQUENCE is derived from the record's last update (seconds since 2020),
  so it only ever increases when the record changes. Seconds keep it inside
  32-bit integers that some clients assume; two edits in the same second
  share a SEQUENCE (LAST-MODIFIED still differs).
- Cancelled classes are kept with STATUS:CANCELLED so subscribed clients
  remove or strike them.
- Lines are folded at 75 octets and TEXT values escaped.
"""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from app.schemas.calendar import CalendarEvent

EPOCH = datetime(2020, 1, 1, tzinfo=UTC)
PRODID = "-//OpenCampus//Academic Calendar//EN"


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def fold(line: str) -> str:
    """Fold to 75 octets per line without splitting a UTF-8 character."""
    out, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode())
        if size + n > (75 if not out else 74):
            out.append(current)
            current, size = "", 0
        current += ch
        size += n
    out.append(current)
    return "\r\n ".join(out)


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _event(e: CalendarEvent, stamp: str, origin: str | None) -> list[str]:
    lines = ["BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{stamp}"]
    if e.all_day:
        lines += [f"DTSTART;VALUE=DATE:{e.local_date:%Y%m%d}", f"DTEND;VALUE=DATE:{e.local_date + timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT"]
    else:
        lines.append(f"DTSTART:{_utc(e.starts_at)}")
        lines.append(f"DTEND:{_utc(e.ends_at)}" if e.ends_at > e.starts_at else "DURATION:PT0S")
        if e.kind == "deadline":
            lines.append("TRANSP:TRANSPARENT")
    lines += [
        f"SUMMARY:{escape(e.title)}",
        f"SEQUENCE:{max(0, int((e.updated_at - EPOCH).total_seconds()))}",
        f"LAST-MODIFIED:{_utc(e.updated_at)}",
        f"STATUS:{'CANCELLED' if e.status == 'cancelled' else 'CONFIRMED'}",
        f"CATEGORIES:{e.kind.upper()}",
    ]
    if e.location:
        lines.append(f"LOCATION:{escape(e.location)}")
    if e.detail:
        lines.append(f"DESCRIPTION:{escape(e.detail)}")
    if origin and e.link:
        lines.append(f"URL:{origin.rstrip('/')}{e.link}")
    lines.append("END:VEVENT")
    return lines


def render(events: Iterable[CalendarEvent], *, name: str, timezone: str, origin: str | None = None, now: datetime | None = None) -> str:
    stamp = _utc(now or datetime.now(UTC))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{escape(name)}", f"X-WR-TIMEZONE:{timezone}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for e in events:
        lines += _event(e, stamp, origin)
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
