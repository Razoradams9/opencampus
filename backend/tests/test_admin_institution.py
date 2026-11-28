"""M5.1: institution dashboard and settings."""

from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers import create_course


def iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat()


def coursework(actor, subject_id, **overrides):
    body = {"title": "PS", "instructions": "Do it.", "available_from": iso(timedelta(days=-1)), "due_at": iso(timedelta(days=5)), "max_marks": 10, **overrides}
    a = actor.post(f"/api/academic/subjects/{subject_id}/assignments", body).json()
    return actor.post(f"/api/academic/assignments/{a['id']}/publish").json()


def test_overview_counts_real_records(teaching):
    admin, faculty, student = teaching["admin"], teaching["faculty"], teaching["student"]
    # Extra state: a suspended student, an archived course, an announcement, assignments, submissions.
    admin.patch(f"/api/institution/members/{teaching['student2'].membership_id}", {"status": "suspended"})
    old = create_course(admin, code="OLD")
    admin.post(f"/api/academic/courses/{old['id']}/archive")
    soon = coursework(faculty, teaching["cs101"]["id"], title="Due soon")
    coursework(faculty, teaching["cs101"]["id"], title="Far away", due_at=iso(timedelta(days=30)))
    graded = coursework(faculty, teaching["cs101"]["id"], title="Graded one", due_at=iso(timedelta(days=3)))
    student.post(f"/api/academic/assignments/{soon['id']}/submissions", {"body": "a"})
    s2 = student.post(f"/api/academic/assignments/{graded['id']}/submissions", {"body": "b"}).json()
    faculty.post(f"/api/academic/submissions/{s2['id']}/grades", {"marks_awarded": 5})
    admin.post("/api/academic/announcements", {"title": "Hello", "body": "x", "audience": "institution"})  # draft: not counted
    pub = admin.post("/api/academic/announcements", {"title": "Live", "body": "x", "audience": "course", "course_id": teaching["course"]["id"]}).json()
    admin.post(f"/api/academic/announcements/{pub['id']}/publish")
    # Halvard activity must not leak into Aldermoor's figures.
    other = teaching["other_admin"]
    other.post("/api/academic/announcements", {"title": "Halvard", "body": "x", "audience": "institution"})

    o = admin.get("/api/admin/overview").json()
    assert o["institution"]["slug"] == "aldermoor"
    # Members: admin, faculty, faculty2, student active; student2 suspended.
    assert o["people"] == {"students": 1, "faculty": 2, "admins": 1, "suspended": 1}
    assert o["academics"]["active_courses"] == 1  # BSC-CS; OLD archived
    assert o["academics"]["active_subjects"] == 2
    assert o["academics"]["active_enrolments"] == 1
    assert o["academics"]["active_faculty_assignments"] == 2
    assert o["coursework"] == {"upcoming_assignments": 2, "pending_submissions": 1, "submissions_last_7_days": 2}
    assert [d["title"] for d in o["upcoming_deadlines"]] == ["Graded one", "Due soon"]
    assert o["upcoming_deadlines"][1]["submitted_students"] == 1 and o["upcoming_deadlines"][1]["enrolled_students"] == 1
    assert [(a["title"], a["target_code"]) for a in o["recent_announcements"]] == [("Live", "BSC-CS")]


def test_overview_of_empty_institution(college):
    o = college["other_admin"].get("/api/admin/overview").json()
    assert o["people"]["admins"] == 1 and o["people"]["students"] == 1
    assert o["academics"]["active_courses"] == 0 and o["upcoming_deadlines"] == [] and o["recent_announcements"] == []


def test_settings_read_and_update(college):
    admin = college["admin"]
    s = admin.get("/api/admin/institution").json()
    assert s["name"] == "Aldermoor College" and s["description"] is None and s["timezone"] == "UTC"
    updated = admin.patch("/api/admin/institution", {
        "name": " Aldermoor  College of Science ",
        "description": "A small college.",
        "contact_email": "Office@Aldermoor.Example",
        "contact_phone": "+44 (0)20 7946 0000",
        "website_url": "https://aldermoor.example",
        "address": "1 College Road",
        "current_academic_year": "2026-27",
        "current_academic_period": "Semester 1",
    }).json()
    assert updated["name"] == "Aldermoor College of Science"
    assert updated["contact_email"] == "Office@aldermoor.example"  # domain normalised by the validator
    assert updated["current_academic_year"] == "2026-27"
    cleared = admin.patch("/api/admin/institution", {"description": None, "website_url": None}).json()
    assert cleared["description"] is None and cleared["website_url"] is None and cleared["address"] == "1 College Road"
    # The rename is visible to every member through /api/auth/me.
    assert college["student"].get("/api/auth/me").json()["active_institution"]["name"] == "Aldermoor College of Science"


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  "},
        {"name": None},
        {"contact_email": "not-an-email"},
        {"contact_phone": "call me maybe"},
        {"website_url": "javascript:alert(1)"},
        {"current_academic_year": "2026"},
        {"current_academic_year": "2026-28"},
        {"description": "x" * 4001},
        # Platform-managed fields are not accepted from college admins.
        {"slug": "renamed"},
        {"status": "suspended"},
        {"timezone": "Asia/Kolkata"},
        {"allow_self_registration": True},
        {"id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_settings_validation(college, body):
    assert college["admin"].patch("/api/admin/institution", body).status_code == 422


@pytest.mark.parametrize("role", ["student", "faculty"])
def test_non_admins_denied(college, role):
    actor = college[role]
    for r in (actor.get("/api/admin/overview"), actor.get("/api/admin/institution"), actor.patch("/api/admin/institution", {"name": "Mine"})):
        assert r.status_code == 403 and r.json()["code"] == "insufficient_role"
    assert college["admin"].get("/api/admin/institution").json()["name"] == "Aldermoor College"


def test_platform_admin_without_membership_denied(make_client, college):
    from tests.helpers import Actor, login, make_user

    make_user("root@platform.example", [], platform_admin=True)
    c = make_client(client_host="10.251.0.1")
    operator = Actor(c, login(c, "root@platform.example"), None)
    assert operator.get("/api/admin/overview").json()["code"] == "tenant_required"


def test_cross_institution_isolation(college):
    college["other_admin"].patch("/api/admin/institution", {"description": "Halvard only"})
    assert college["admin"].get("/api/admin/institution").json()["description"] is None
    assert college["other_admin"].get("/api/admin/institution").json()["slug"] == "halvard"


def test_unauthenticated(client):
    assert client.get("/api/admin/overview").status_code == 401
