"""Periodic work: retry events the request path did not finish, and send
deadline reminders. Runs in a daemon thread of the API process every
OPENCAMPUS_NOTIFICATIONS_SWEEP_SECONDS (0 disables), and is callable
directly (tests, or `python -m app.cli notifications-sweep` from a cron job).
Safe to run concurrently: events are claimed with SKIP LOCKED and
notifications are deduplicated."""

import logging
import threading
from datetime import timedelta

from sqlalchemy import and_, select

from app.core.security import utcnow
from app.db.session import session_factory, set_db_context
from app.models import (
    Assignment,
    Institution,
    InstitutionStatus,
    NotificationEvent,
    NotificationKind,
    PublicationStatus,
    Subject,
    Submission,
)
from app.notifications import recipients as R
from app.notifications.dispatch import MAX_ATTEMPTS, Draft, _local, deliver, process_event

log = logging.getLogger("opencampus.notifications")
REMINDER_WINDOW = timedelta(hours=24)


def sweep() -> dict:
    stats = {"events": 0, "reminders": 0}
    with session_factory()() as db:
        institutions = list(db.scalars(select(Institution.id).where(Institution.status == InstitutionStatus.active)))
    for iid in institutions:
        with session_factory()() as db:
            set_db_context(db, tenant_id=iid)
            pending = list(db.scalars(select(NotificationEvent.id).where(
                NotificationEvent.institution_id == iid, NotificationEvent.processed_at.is_(None), NotificationEvent.attempts < MAX_ATTEMPTS,
            ).order_by(NotificationEvent.created_at).limit(500)))
        for event_id in pending:
            process_event(event_id, iid)
            stats["events"] += 1
        stats["reminders"] += _reminders(iid)
    return stats


def _reminders(iid) -> int:
    now = utcnow()
    sent = 0
    with session_factory()() as db:
        set_db_context(db, tenant_id=iid)
        due = db.execute(select(Assignment, Subject.code).join(Subject, and_(Subject.institution_id == Assignment.institution_id, Subject.id == Assignment.subject_id)).where(
            Assignment.institution_id == iid, Assignment.status == PublicationStatus.published,
            Assignment.available_from <= now, Assignment.due_at > now, Assignment.due_at <= now + REMINDER_WINDOW,
        )).all()
        for a, code in due:
            students = R.students_of_course(db, iid, a.course_id)
            submitted = set(db.scalars(select(Submission.student_membership_id).where(Submission.institution_id == iid, Submission.assignment_id == a.id)))
            for r in students:
                if r.membership_id in submitted:
                    continue
                draft = Draft([r], f"Due soon in {code}: {a.title}", f"Due {_local(db, iid, a.due_at)}. You have not submitted yet.",
                              "assignment", a.id, f"due:{a.id}", a.due_at)
                sent += deliver(db, iid, NotificationKind.assignment_due_soon, draft)
        db.commit()
    return sent




class Sweeper:
    def __init__(self, interval: int):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="notification-sweeper", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                sweep()
            except Exception as exc:  # noqa: BLE001
                log.warning("notification sweep failed: %s", type(exc).__name__)
