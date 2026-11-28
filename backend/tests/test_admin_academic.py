"""M5.3: academic administration through the existing academic API, as the
admin UI uses it. Focus: end-to-end admin flows, the new enrolment period
filter, role restrictions and isolation."""

import pytest

from tests.helpers import assign_faculty, create_course, create_subject, enrol


def test_course_structure_administration(college):
    admin = college["admin"]
    course = create_course(admin, code="MSC-DS", name="M.Sc. Data Science", degree_level="master", duration_semesters=4)
    s1 = create_subject(admin, course["id"], code="DS501", semester=1, credits=4)
    create_subject(admin, course["id"], code="DS502", semester=2, credits=3.5)
    admin.patch(f"/api/academic/subjects/{s1['id']}", {"credits": 5, "semester": 2})
    admin.patch(f"/api/academic/courses/{course['id']}", {"description": "Two years."})
    structure = admin.get(f"/api/academic/courses/{course['id']}/subjects").json()
    assert [(s["code"], s["semester"], s["credits"]) for s in structure] == [("DS501", 2, 5.0), ("DS502", 2, 3.5)]
    assert admin.post(f"/api/academic/courses/{course['id']}/archive").json()["status"] == "archived"
    # History preserved: subjects remain readable to admins.
    assert len(admin.get(f"/api/academic/courses/{course['id']}/subjects").json()) == 2


def test_enrolment_management_with_period_filter(college):
    admin = college["admin"]
    course = create_course(admin)
    a = enrol(admin, college["student"].membership_id, course["id"], period="Semester 1")
    enrol(admin, college["student2"].membership_id, course["id"], period="Semester 2")
    s1 = admin.get("/api/academic/enrolments?academic_period=Semester%20%201").json()  # whitespace-normalised
    assert [e["student"]["full_name"] for e in s1] == ["Maya Okafor"]
    admin.patch(f"/api/academic/enrolments/{a['id']}", {"status": "suspended"})
    assert [e["status"] for e in admin.get(f"/api/academic/enrolments?student_membership_id={college['student'].membership_id}").json()] == ["suspended"]
    # The admin member view lists the same history.
    detail = admin.get(f"/api/admin/members/{college['student'].membership_id}").json()
    assert [(e["course_code"], e["status"]) for e in detail["enrolments"]] == [("BSC-CS", "suspended")]


def test_faculty_assignment_and_responsibilities(college):
    admin = college["admin"]
    course = create_course(admin)
    subj = create_subject(admin, course["id"])
    a = assign_faculty(admin, subj["id"], college["faculty"].membership_id)
    listed = admin.get(f"/api/academic/faculty-assignments?faculty_membership_id={college['faculty'].membership_id}").json()
    assert [x["subject"]["code"] for x in listed] == ["CS101"]
    assert admin.post(f"/api/academic/faculty-assignments/{a['id']}/end").json()["status"] == "ended"
    detail = admin.get(f"/api/admin/members/{college['faculty'].membership_id}").json()
    assert [(t["subject_code"], t["status"]) for t in detail["teaching"]] == [("CS101", "ended")]
    # Students cannot be assigned to teach.
    r = admin.post("/api/academic/faculty-assignments", {"subject_id": subj["id"], "faculty_membership_id": str(college["student"].membership_id), "academic_year": "2026-27", "academic_period": "S1"})
    assert r.json()["code"] == "not_an_active_faculty"


def test_timetable_management_and_conflicts(college):
    admin = college["admin"]
    course = create_course(admin)
    subj = create_subject(admin, course["id"])
    a = assign_faculty(admin, subj["id"], college["faculty"].membership_id)
    room = admin.post("/api/academic/rooms", {"name": "Hall", "capacity": 80}).json()
    s = admin.post("/api/academic/timetable/sessions", {"faculty_assignment_id": a["id"], "room_id": room["id"], "start_at": "2027-02-01T09:00:00Z", "end_at": "2027-02-01T10:00:00Z"})
    assert s.status_code == 201
    clash = admin.post("/api/academic/timetable/sessions", {"faculty_assignment_id": a["id"], "start_at": "2027-02-01T09:30:00Z", "end_at": "2027-02-01T10:30:00Z"})
    assert clash.status_code == 409 and clash.json()["code"] == "faculty_conflict"
    moved = admin.patch(f"/api/academic/timetable/sessions/{s.json()['id']}", {"start_at": "2027-02-01T11:00:00Z", "end_at": "2027-02-01T12:00:00Z"})
    assert moved.status_code == 200
    week = admin.get(f"/api/academic/timetable?week=2027-02-01&course_id={course['id']}").json()
    assert [x["start_at"] for x in week["sessions"]] == ["2027-02-01T11:00:00Z"]


@pytest.mark.parametrize("role", ["student", "faculty"])
def test_admin_writes_denied_to_other_roles(college, role):
    actor = college[role]
    course = create_course(college["admin"])
    checks = [
        actor.post("/api/academic/courses", {"name": "x", "code": "X1", "degree_level": "other", "duration_semesters": 1}),
        actor.patch(f"/api/academic/courses/{course['id']}", {"name": "x"}),
        actor.post("/api/academic/enrolments", {"student_membership_id": str(college["student"].membership_id), "course_id": course["id"], "academic_year": "2026-27", "academic_period": "S1"}),
        actor.post("/api/academic/rooms", {"name": "Mine"}),
        actor.get("/api/academic/timetable"),
        actor.get("/api/admin/members?role=student"),
    ]
    assert [r.status_code for r in checks] == [403] * len(checks)


def test_cross_institution_admin_denied(college):
    other = college["other_admin"]
    course = create_course(college["admin"])
    assert other.get(f"/api/academic/courses/{course['id']}").status_code == 404
    assert other.get(f"/api/academic/enrolments?course_id={course['id']}").json() == []
    assert other.get(f"/api/admin/members/{college['student'].membership_id}").status_code == 404
