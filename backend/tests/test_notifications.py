"""M7.2: in-app notifications (outbox dispatch, inbox, preferences)."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from app.db.session import session_factory, set_db_context
from app.models import Notification, NotificationEvent, NotificationKind
from app.notifications import dispatch
from app.notifications.sweeper import sweep
from tests.test_announcements import post as announce
from tests.test_community import community, reply, thread
from tests.test_coursework import make as assignment, submit

UTC = timezone.utc


def inbox(actor, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    r = actor.get(f"/api/notifications?{query}")
    assert r.status_code == 200, r.text
    return r.json()


def unread(actor) -> int:
    return actor.get("/api/notifications/unread-count").json()["unread"]


def kinds(actor) -> list[str]:
    return [n["kind"] for n in inbox(actor)]


# ---- Creation & event integration ------------------------------------------------


def test_announcement_reaches_its_audience_only(teaching):
    a = announce(teaching["faculty"], audience="subject_students", subject_id=teaching["cs101"]["id"], title="Quiz on Friday", priority="important")
    [n] = inbox(teaching["student"])
    assert n["kind"] == "announcement_published" and n["title"] == "Important: Quiz on Friday"
    assert n["ref_kind"] == "announcement" and n["ref_id"] == a["id"] and n["read"] is False and n["category"] == "announcements"
    assert n["created_at"].endswith("Z")
    assert inbox(teaching["student2"]) == []  # not enrolled
    assert inbox(teaching["faculty"]) == []  # the author is not notified of their own post
    assert inbox(teaching["faculty2"]) == []  # subject_students excludes other faculty
    assert inbox(teaching["other_student"]) == []


def test_drafts_do_not_notify(teaching):
    announce(teaching["admin"], publish=False, audience="institution")
    assignment(teaching["faculty"], teaching["cs101"]["id"], publish=False)
    assert inbox(teaching["student"]) == []


def test_assignment_lifecycle(teaching):
    faculty, student = teaching["faculty"], teaching["student"]
    a = assignment(faculty, teaching["cs101"]["id"], title="Recursion drill")
    [n] = inbox(student)
    assert n["kind"] == "assignment_published" and "CS101" in n["title"] and n["ref_id"] == a["id"]
    s = submit(student, a["id"]).json()
    [received] = inbox(faculty)
    assert received["kind"] == "submission_received" and "Maya Okafor" in received["message"]
    assert inbox(teaching["faculty2"]) == []  # does not teach CS101
    faculty.post(f"/api/academic/submissions/{s['id']}/grades", {"marks_awarded": 18, "feedback": "Nice"})
    graded = inbox(student)[0]
    assert graded["kind"] == "submission_graded" and graded["message"] == "18 / 20 with feedback."
    # Archive then re-publish is not possible; re-publishing an already-published one is a no-op.
    faculty.post(f"/api/academic/assignments/{a['id']}/publish")
    assert kinds(student).count("assignment_published") == 1


def test_timetable_change_and_cancellation(teaching):
    admin = teaching["admin"]
    fa = admin.get("/api/academic/faculty-assignments").json()
    fa_id = next(x["id"] for x in fa if x["subject"]["id"] == teaching["cs101"]["id"])
    start = (datetime.now(UTC) + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)
    s = admin.post("/api/academic/timetable/sessions", {"faculty_assignment_id": fa_id, "start_at": start.isoformat(),
                                                        "end_at": (start + timedelta(hours=1)).isoformat()}).json()
    assert inbox(teaching["student"]) == []  # creating a session is not a change
    admin.patch(f"/api/academic/timetable/sessions/{s['id']}", {"start_at": (start + timedelta(hours=2)).isoformat(),
                                                                "end_at": (start + timedelta(hours=3)).isoformat()})
    admin.post(f"/api/academic/timetable/sessions/{s['id']}/cancel")
    for actor in (teaching["student"], teaching["faculty"]):
        assert kinds(actor) == ["session_cancelled", "session_changed"]
    assert inbox(teaching["student2"]) == []


def test_community_activity(teaching):
    faculty, student = teaching["faculty"], teaching["student"]
    c = community(teaching["admin"], kind="subject", subject_id=teaching["cs101"]["id"], name="CS101 forum")
    t = thread(faculty, c["id"], title="Week 1 questions")
    assert [n["kind"] for n in inbox(student)] == ["community_thread"]
    assert inbox(student)[0]["ref_kind"] == "thread" and inbox(student)[0]["ref_id"] == t["id"]
    assert inbox(teaching["student2"]) == []  # cannot see the community
    reply(student, t["id"], "What about base cases?")
    [r] = inbox(faculty)
    assert r["kind"] == "community_reply" and r["message"].startswith("Maya Okafor: ")
    # Student threads do not broadcast to the whole community.
    thread(student, c["id"], title="Study group?")
    assert [n["kind"] for n in inbox(faculty)] == ["community_reply"]


def test_role_change_is_essential(teaching):
    teaching["student"].put("/api/notifications/preferences", {k: False for k in ("announcements", "assignments", "assignment_reminders", "timetable", "community")})
    r = teaching["admin"].patch(f"/api/admin/members/{teaching['student2'].membership_id}", {"role": "faculty"})
    assert r.status_code == 200, r.text
    [n] = inbox(teaching["student2"])
    assert n["kind"] == "membership_changed" and n["category"] is None and "faculty" in n["message"]


# ---- Inbox: unread counts and read state ----------------------------------------


def test_unread_counts_and_read_state(teaching):
    student = teaching["student"]
    for i in range(3):
        announce(teaching["admin"], audience="institution", title=f"Notice {i}")
    assert unread(student) == 3 and unread(teaching["student2"]) == 3
    first = inbox(student)[0]
    marked = student.post(f"/api/notifications/{first['id']}/read").json()
    assert marked["read"] is True
    assert student.post(f"/api/notifications/{first['id']}/read").json()["read"] is True  # idempotent
    assert unread(student) == 2 and len(inbox(student, unread_only="true")) == 2
    assert student.post("/api/notifications/read-all").json() == {"unread": 0}
    assert unread(student) == 0 and len(inbox(student)) == 3
    assert unread(teaching["student2"]) == 3  # other users unaffected
    assert len(inbox(student, limit=2)) == 2 and len(inbox(student, limit=2, offset=2)) == 1


def test_expired_notifications_hidden(teaching):
    announce(teaching["admin"], audience="institution", expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat())
    assert unread(teaching["student"]) == 1
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id, user_id=teaching["student"].user.id)
        db.execute(text("UPDATE notifications SET expires_at = now() - interval '1 minute'"))
        db.commit()
    assert unread(teaching["student"]) == 0 and inbox(teaching["student"]) == []


# ---- Isolation ---------------------------------------------------------------------


def test_recipient_isolation(teaching):
    announce(teaching["admin"], audience="institution")
    mine = inbox(teaching["student"])[0]
    for other in (teaching["student2"], teaching["faculty"], teaching["other_student"], teaching["other_admin"]):
        r = other.post(f"/api/notifications/{mine['id']}/read")
        assert r.status_code == 404 and r.json()["code"] == "notification_not_found"
    assert inbox(teaching["student"])[0]["read"] is False
    assert teaching["student"].post(f"/api/notifications/{uuid.uuid4()}/read").status_code == 404


def test_cross_institution_denial(teaching):
    announce(teaching["admin"], audience="institution")
    announce(teaching["other_admin"], audience="institution", title="Halvard notice")
    assert [n["title"] for n in inbox(teaching["other_student"])] == ["Halvard notice"]
    assert all(n["title"] != "Halvard notice" for n in inbox(teaching["student"]))
    # Client-supplied tenant hints are ignored.
    r = teaching["student"].get(f"/api/notifications?institution_id={teaching['halvard'].id}")
    assert [n["title"] for n in r.json()] == ["Notice"]


def test_rls_scopes_rows_to_owner(teaching):
    announce(teaching["admin"], audience="institution")
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id, user_id=teaching["student"].user.id)
        rows = db.scalars(select(Notification)).all()
        assert rows and {n.user_id for n in rows} == {teaching["student"].user.id}
        # Another user's notification cannot be updated even by id.
        theirs = db.execute(text("UPDATE notifications SET read_at = now() WHERE user_id <> :me"), {"me": teaching["student"].user.id})
        assert theirs.rowcount == 0
        db.rollback()
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["halvard"].id, user_id=teaching["student"].user.id)
        assert db.scalar(select(func.count()).select_from(Notification)) == 0
    with session_factory()() as db:  # no DELETE grant: history is kept
        set_db_context(db, tenant_id=teaching["aldermoor"].id, user_id=teaching["student"].user.id)
        try:
            db.execute(text("DELETE FROM notifications"))
            raise AssertionError("delete should be refused")
        except ProgrammingError:
            db.rollback()


# ---- Preferences --------------------------------------------------------------------


def test_preferences_defaults_and_update(teaching):
    student = teaching["student"]
    prefs = student.get("/api/notifications/preferences").json()
    assert prefs == {"announcements": True, "assignments": True, "assignment_reminders": True, "timetable": True, "community": True, "essential": ["account"]}
    updated = student.put("/api/notifications/preferences", {"announcements": False}).json()
    assert updated["announcements"] is False and updated["community"] is True
    assert student.put("/api/notifications/preferences", {"community": False}).json()["announcements"] is False  # merged
    assert teaching["student2"].get("/api/notifications/preferences").json()["announcements"] is True
    for bad in ({"account": False}, {"essential": []}, {"announcements": "nope"}, {"user_id": str(teaching["student2"].user.id)}):
        assert student.put("/api/notifications/preferences", bad).status_code == 422


def test_preference_enforcement(teaching):
    student = teaching["student"]
    student.put("/api/notifications/preferences", {"announcements": False, "assignments": False})
    announce(teaching["admin"], audience="institution")
    assignment(teaching["faculty"], teaching["cs101"]["id"])
    assert inbox(student) == []
    assert kinds(teaching["student2"]) == ["announcement_published"]  # others unaffected
    student.put("/api/notifications/preferences", {"announcements": True})
    announce(teaching["admin"], audience="institution", title="Second")
    assert kinds(student) == ["announcement_published"]


# ---- Duplicates, retries, reminders ------------------------------------------------


def test_duplicate_prevention(teaching):
    a = announce(teaching["admin"], audience="institution")
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        [ev] = db.scalars(select(NotificationEvent)).all()
        assert ev.processed_at is not None
        db.execute(text("UPDATE notification_events SET processed_at = NULL"))  # simulate redelivery
        db.commit()
    dispatch.process_event(ev.id, teaching["aldermoor"].id)
    dispatch.process_event(ev.id, teaching["aldermoor"].id)
    with session_factory()() as db:  # a second event for the same record also deduplicates
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        dup = NotificationEvent(id=uuid.uuid4(), institution_id=teaching["aldermoor"].id, kind=NotificationKind.announcement_published, ref_id=uuid.UUID(a["id"]))
        db.add(dup)
        db.commit()
    sweep()
    assert len(inbox(teaching["student"])) == 1 and unread(teaching["student2"]) == 1


def test_failures_are_retried_and_do_not_block(teaching, monkeypatch, caplog):
    def boom(db, ev):
        raise RuntimeError("secret title text")

    monkeypatch.setitem(dispatch.BUILDERS, NotificationKind.announcement_published, boom)
    announce(teaching["admin"], audience="institution", title="Secret title text")  # request still succeeds
    assert inbox(teaching["student"]) == []
    assert "secret" not in caplog.text.lower() and "RuntimeError" in caplog.text
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        [ev] = db.scalars(select(NotificationEvent)).all()
        assert ev.processed_at is None and ev.attempts == 1 and ev.last_error == "RuntimeError"
    monkeypatch.undo()
    assert sweep()["events"] == 1
    assert len(inbox(teaching["student"])) == 1


def test_rolled_back_change_emits_nothing(teaching):
    # Publishing an expired draft fails after validation; no event may survive.
    r = teaching["admin"].post("/api/academic/announcements", {"title": "x", "body": "y", "audience": "institution",
                                                                "expires_at": (datetime.now(UTC) + timedelta(seconds=1)).isoformat()})
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        db.execute(text("UPDATE announcements SET expires_at = now() - interval '1 second'"))
        db.commit()
    assert teaching["admin"].post(f"/api/academic/announcements/{r.json()['id']}/publish").status_code == 422
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        assert db.scalar(select(func.count()).select_from(NotificationEvent)) == 0


def test_deadline_reminders(teaching):
    faculty, student = teaching["faculty"], teaching["student"]
    soon = assignment(faculty, teaching["cs101"]["id"], title="Due tomorrow", due_at=(datetime.now(UTC) + timedelta(hours=10)).isoformat())
    assignment(faculty, teaching["cs101"]["id"], title="Due next week")
    student.post("/api/notifications/read-all")
    assert sweep()["reminders"] == 1
    sweep()  # idempotent
    reminders = [n for n in inbox(student) if n["kind"] == "assignment_due_soon"]
    assert len(reminders) == 1 and reminders[0]["ref_id"] == soon["id"] and "Due tomorrow" in reminders[0]["title"]
    # Submitted students and opted-out students get none.
    other = assignment(faculty, teaching["cs101"]["id"], title="Also soon", due_at=(datetime.now(UTC) + timedelta(hours=5)).isoformat())
    submit(student, other["id"])
    sweep()
    assert [n["ref_id"] for n in inbox(student) if n["kind"] == "assignment_due_soon"] == [soon["id"]]


def test_reminder_preference(teaching):
    teaching["student"].put("/api/notifications/preferences", {"assignment_reminders": False})
    assignment(teaching["faculty"], teaching["cs101"]["id"], due_at=(datetime.now(UTC) + timedelta(hours=3)).isoformat())
    assert sweep()["reminders"] == 0
    assert kinds(teaching["student"]) == ["assignment_published"]


def test_requires_authentication(client):
    for path in ("/api/notifications", "/api/notifications/unread-count", "/api/notifications/preferences"):
        assert client.get(path).status_code == 401
