"""Transactional outbox. emit() adds an event row to the caller's session;
after that session commits, the event is dispatched. If the transaction
rolls back, the event never existed."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from app.models import NotificationEvent, NotificationKind

log = logging.getLogger("opencampus.notifications")
_PENDING = "notification_events_pending"
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")


def emit(db: Session, institution_id: uuid.UUID, kind: NotificationKind, ref_id: uuid.UUID, *,
         actor_user_id: uuid.UUID | None = None, payload: dict | None = None) -> None:
    event = NotificationEvent(id=uuid.uuid4(), institution_id=institution_id, kind=kind, ref_id=ref_id,
                              actor_user_id=actor_user_id, payload=payload)
    db.add(event)
    db.info.setdefault(_PENDING, []).append((event.id, institution_id))


@sa_event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    pending = session.info.pop(_PENDING, None)
    if not pending:
        return
    from app.core.config import get_settings
    from app.notifications.dispatch import process_event

    inline = get_settings().notifications_dispatch == "inline"
    for event_id, institution_id in pending:
        if inline:
            process_event(event_id, institution_id)  # never raises
        else:
            _executor.submit(process_event, event_id, institution_id)


@sa_event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_PENDING, None)
