"""Extension point for future two-way calendar sync (e.g. Google Calendar,
Microsoft Outlook). NOTHING is implemented: no provider is registered and no
OAuth flow exists. Today OpenCampus offers one-way export only (.ics download
and a tokenised read-only subscription URL).

A real provider would need: per-user OAuth consent and encrypted refresh
tokens, a mapping table (event uid -> remote id), change detection from
CalendarEvent.updated_at, and handling of remote edits (which OpenCampus
would have to ignore or reject, since the timetable is authoritative).
"""

from typing import Protocol

from app.schemas.calendar import CalendarEvent


class CalendarSyncProvider(Protocol):
    name: str

    def push(self, user_ref: str, events: list[CalendarEvent]) -> None:
        """Create or update remote events, keyed by CalendarEvent.uid."""

    def remove(self, user_ref: str, uids: list[str]) -> None:
        """Delete remote events that no longer exist in OpenCampus."""


PROVIDERS: dict[str, CalendarSyncProvider] = {}  # intentionally empty
