"""M7.1: communities and discussions."""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from app.db.session import session_factory, set_db_context
from app.models import Community, DiscussionReply, DiscussionThread
from tests.helpers import create_course


def community(actor, **fields):
    r = actor.post("/api/community/communities", {"name": fields.pop("name", "Community"), **fields})
    assert r.status_code == 201, r.text
    return r.json()


def thread(actor, cid, title="Question about recursion", body="How does the base case work?"):
    r = actor.post(f"/api/community/communities/{cid}/threads", {"title": title, "body": body})
    assert r.status_code == 201, r.text
    return r.json()


def reply(actor, tid, body="Think of the smallest input."):
    return actor.post(f"/api/community/threads/{tid}/replies", {"body": body})


@pytest.fixture
def spaces(teaching):
    admin = teaching["admin"]
    other_course = create_course(admin, code="BA-ENG")
    return {
        "campus": community(admin, name="Aldermoor commons", kind="institution"),
        "course": community(admin, name="BSC-CS cohort", kind="course", course_id=teaching["course"]["id"]),
        "cs101": community(teaching["faculty"], name="CS101 discussion", kind="subject", subject_id=teaching["cs101"]["id"]),
        "cs102": community(teaching["faculty2"], name="CS102 discussion", kind="subject", subject_id=teaching["cs102"]["id"]),
        "eng": community(admin, name="BA-ENG cohort", kind="course", course_id=other_course["id"]),
    }


def names(actor):
    return {c["name"] for c in actor.get("/api/community/communities").json()}


# ---- Visibility ---------------------------------------------------------------------


def test_visibility_follows_enrolment_and_teaching(teaching, spaces):
    assert names(teaching["student"]) == {"Aldermoor commons", "BSC-CS cohort", "CS101 discussion", "CS102 discussion"}
    assert names(teaching["student2"]) == {"Aldermoor commons"}  # not enrolled
    assert names(teaching["faculty"]) == {"Aldermoor commons", "BSC-CS cohort", "CS101 discussion"}
    assert names(teaching["admin"]) == {c["name"] for c in spaces.values()}
    assert teaching["student2"].get(f"/api/community/communities/{spaces['course']['id']}").status_code == 404
    assert teaching["student2"].get(f"/api/community/communities/{spaces['cs101']['id']}/threads").status_code == 404
    assert teaching["faculty"].get(f"/api/community/communities/{spaces['cs102']['id']}").status_code == 404


def test_withdrawal_removes_access(teaching, spaces):
    t = thread(teaching["student"], spaces["cs101"]["id"])
    enrolment = teaching["student"].get("/api/academic/enrolments/me").json()[0]
    teaching["admin"].patch(f"/api/academic/enrolments/{enrolment['id']}", {"status": "withdrawn"})
    assert teaching["student"].get(f"/api/community/threads/{t['id']}").status_code == 404
    assert reply(teaching["student"], t["id"]).status_code == 404


# ---- Creation rights ----------------------------------------------------------------


def test_who_may_create_communities(teaching, spaces):
    student, faculty = teaching["student"], teaching["faculty"]
    assert student.post("/api/community/communities", {"name": "Mine", "kind": "institution"}).status_code == 403
    assert student.post("/api/community/communities", {"name": "Mine", "kind": "subject", "subject_id": teaching["cs101"]["id"]}).status_code == 403
    assert faculty.post("/api/community/communities", {"name": "X", "kind": "institution"}).json()["code"] == "not_permitted"
    assert faculty.post("/api/community/communities", {"name": "X", "kind": "course", "course_id": teaching["course"]["id"]}).status_code == 403
    assert faculty.post("/api/community/communities", {"name": "X", "kind": "subject", "subject_id": teaching["cs102"]["id"]}).status_code == 403
    for body in ({"name": "X", "kind": "subject"}, {"name": "X", "kind": "institution", "course_id": str(uuid.uuid4())},
                 {"name": " ", "kind": "institution"}, {"name": "X", "kind": "institution", "institution_id": str(uuid.uuid4())},
                 {"name": "X", "kind": "institution", "created_by_membership_id": str(uuid.uuid4())}):
        assert teaching["admin"].post("/api/community/communities", body).status_code == 422


# ---- Threads, replies, authorship ------------------------------------------------------


def test_threads_and_replies(teaching, spaces):
    student, faculty = teaching["student"], teaching["faculty"]
    t = thread(student, spaces["cs101"]["id"])
    assert t["author"]["full_name"] == "Maya Okafor" and t["author"]["role"] == "student" and t["is_author"] is True
    r = reply(faculty, t["id"])
    assert r.status_code == 201 and r.json()["author"]["role"] == "faculty"
    detail = student.get(f"/api/community/threads/{t['id']}").json()
    assert detail["reply_count"] == 1 and detail["replies"][0]["is_author"] is False and detail["can_reply"] is True
    listing = student.get(f"/api/community/communities/{spaces['cs101']['id']}/threads").json()
    assert [x["id"] for x in listing] == [t["id"]] and listing[0]["reply_count"] == 1


def test_author_cannot_be_spoofed(teaching, spaces):
    body = {"title": "x", "body": "y", "author_membership_id": str(teaching["faculty"].membership_id)}
    assert teaching["student"].post(f"/api/community/communities/{spaces['campus']['id']}/threads", body).status_code == 422
    assert teaching["student"].post(f"/api/community/communities/{spaces['campus']['id']}/threads", {"title": "x", "body": "y", "pinned": True}).status_code == 422


def test_only_authors_edit_and_history_is_kept(teaching, spaces):
    student, other = teaching["student"], teaching["faculty"]
    t = thread(student, spaces["cs101"]["id"])
    edited = student.patch(f"/api/community/threads/{t['id']}", {"body": "Edited question"}).json()
    assert edited["body"] == "Edited question" and edited["edited_at"]
    assert other.patch(f"/api/community/threads/{t['id']}", {"body": "rewritten"}).json()["code"] == "not_author"
    r = reply(other, t["id"]).json()
    assert student.patch(f"/api/community/replies/{r['id']}", {"body": "rewritten"}).json()["code"] == "not_author"
    assert other.patch(f"/api/community/replies/{r['id']}", {"body": "Clarified."}).json()["body"] == "Clarified."
    # Author removes own reply: body hidden, row kept.
    removed = other.post(f"/api/community/replies/{r['id']}/remove").json()
    assert removed["removed"] is True and removed["body"] is None and removed["removed_by_moderator"] is False
    with session_factory()() as db:
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        assert db.scalar(select(DiscussionReply.body).where(DiscussionReply.id == uuid.UUID(r["id"]))) == "Clarified."


@pytest.mark.parametrize("body", [{"title": " ", "body": "x"}, {"title": "x", "body": "   "}, {"title": "x" * 201, "body": "x"}, {"title": "x", "body": "x" * 20001}])
def test_thread_validation(teaching, spaces, body):
    assert teaching["student"].post(f"/api/community/communities/{spaces['campus']['id']}/threads", body).status_code == 422


# ---- Moderation ---------------------------------------------------------------------------


def test_faculty_moderate_only_their_subjects(teaching, spaces):
    student, faculty, faculty2 = teaching["student"], teaching["faculty"], teaching["faculty2"]
    t = thread(student, spaces["cs101"]["id"])
    assert student.post(f"/api/community/threads/{t['id']}/moderate", {"action": "pin"}).json()["code"] == "not_moderator"
    assert faculty.post(f"/api/community/threads/{t['id']}/moderate", {"action": "pin"}).json()["pinned"] is True
    # faculty2 cannot even see CS101's community.
    assert faculty2.post(f"/api/community/threads/{t['id']}/moderate", {"action": "lock"}).status_code == 404
    # Faculty don't moderate institution or course communities (no admin powers).
    ct = thread(student, spaces["campus"]["id"])
    assert faculty.post(f"/api/community/threads/{ct['id']}/moderate", {"action": "lock"}).status_code == 403
    assert faculty.post(f"/api/community/communities/{spaces['course']['id']}/lock").status_code == 403
    assert teaching["admin"].post(f"/api/community/threads/{ct['id']}/moderate", {"action": "lock"}).json()["locked"] is True


def test_moderator_removal_and_pin_order(teaching, spaces):
    student, faculty = teaching["student"], teaching["faculty"]
    a = thread(student, spaces["cs101"]["id"], title="First")
    b = thread(student, spaces["cs101"]["id"], title="Second")
    faculty.post(f"/api/community/threads/{a['id']}/moderate", {"action": "pin"})
    assert [x["title"] for x in student.get(f"/api/community/communities/{spaces['cs101']['id']}/threads").json()] == ["First", "Second"]
    r = reply(student, b["id"]).json()
    gone = faculty.post(f"/api/community/replies/{r['id']}/remove").json()
    assert gone["removed_by_moderator"] is True
    assert teaching["student2"].post(f"/api/community/replies/{r['id']}/remove").status_code == 404
    removed = faculty.post(f"/api/community/threads/{b['id']}/remove").json()
    assert removed["removed"] and removed["title"] is None and removed["can_reply"] is False


def test_locked_and_archived_enforced(teaching, spaces):
    student, faculty, admin = teaching["student"], teaching["faculty"], teaching["admin"]
    t = thread(student, spaces["cs101"]["id"])
    faculty.post(f"/api/community/threads/{t['id']}/moderate", {"action": "lock"})
    assert reply(student, t["id"]).json()["code"] == "thread_closed"
    assert student.patch(f"/api/community/threads/{t['id']}", {"body": "x"}).json()["code"] == "thread_closed"
    faculty.post(f"/api/community/threads/{t['id']}/moderate", {"action": "unlock"})

    assert faculty.post(f"/api/community/communities/{spaces['cs101']['id']}/lock").json()["status"] == "locked"
    assert student.post(f"/api/community/communities/{spaces['cs101']['id']}/threads", {"title": "x", "body": "y"}).json()["code"] == "community_locked"
    assert reply(student, t["id"]).json()["code"] == "thread_closed"
    assert student.get(f"/api/community/threads/{t['id']}").status_code == 200  # still readable

    admin.post(f"/api/community/communities/{spaces['cs101']['id']}/archive")
    assert "CS101 discussion" not in names(student)
    assert any(c["status"] == "archived" for c in student.get("/api/community/communities?include_archived=true").json())
    assert student.post(f"/api/community/communities/{spaces['cs101']['id']}/threads", {"title": "x", "body": "y"}).json()["code"] == "community_archived"
    assert faculty.post(f"/api/community/threads/{t['id']}/moderate", {"action": "pin"}).json()["code"] == "community_archived"
    assert admin.patch(f"/api/community/communities/{spaces['cs101']['id']}", {"name": "x"}).json()["code"] == "community_archived"
    assert admin.post(f"/api/community/communities/{spaces['cs101']['id']}/restore").json()["status"] == "active"


def test_archived_threads_hidden_from_members(teaching, spaces):
    t = thread(teaching["student"], spaces["cs101"]["id"])
    teaching["faculty"].post(f"/api/community/threads/{t['id']}/moderate", {"action": "archive"})
    assert teaching["student"].get(f"/api/community/threads/{t['id']}").status_code == 404
    assert teaching["student"].get(f"/api/community/communities/{spaces['cs101']['id']}/threads").json() == []
    assert len(teaching["faculty"].get(f"/api/community/communities/{spaces['cs101']['id']}/threads?include_archived=true").json()) == 1


def test_rate_limit(teaching, spaces, clear_of_window_edge):
    t = thread(teaching["student"], spaces["campus"]["id"])
    codes = [reply(teaching["student"], t["id"], f"r{i}").status_code for i in range(10)]
    assert codes[:9] == [201] * 9 and codes[9] == 429  # 1 thread + 9 replies = 10 posts/minute


# ---- Isolation ------------------------------------------------------------------------


def test_cross_institution_denied(teaching, spaces):
    t = thread(teaching["student"], spaces["campus"]["id"])
    other = teaching["other_admin"]
    assert names(other) == set()
    for r in (other.get(f"/api/community/communities/{spaces['campus']['id']}"), other.get(f"/api/community/threads/{t['id']}"),
              reply(other, t["id"]), other.post(f"/api/community/threads/{t['id']}/remove"),
              other.post(f"/api/community/communities/{spaces['campus']['id']}/archive")):
        assert r.status_code == 404
    r = other.post("/api/community/communities", {"name": "x", "kind": "subject", "subject_id": teaching["cs101"]["id"]})
    assert r.status_code == 404


def test_rls_and_no_delete(teaching, spaces):
    thread(teaching["student"], spaces["campus"]["id"])
    community(teaching["other_admin"], name="Halvard commons", kind="institution")
    with session_factory()() as db:
        for tenant, expected in ((teaching["aldermoor"].id, 5), (teaching["halvard"].id, 1), (None, 0)):
            set_db_context(db, tenant_id=tenant)
            assert db.scalar(select(func.count()).select_from(Community)) == expected
        set_db_context(db, tenant_id=teaching["aldermoor"].id)
        for table in ("discussion_replies", "discussion_threads", "communities"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                db.execute(text(f"DELETE FROM {table}"))
            db.rollback()
            set_db_context(db, tenant_id=teaching["aldermoor"].id)
        assert db.scalar(select(func.count()).select_from(DiscussionThread)) == 1
