"""Operator commands. Privileged accounts are created here, never via the API.

    python -m app.cli create-platform-admin --email ops@example.org --name "Ops"
    python -m app.cli seed-demo
    python -m app.cli seed-academic-demo    # courses, timetable, coursework, communities, notifications (after seed-demo)
    python -m app.cli purge-rate-limits
    python -m app.cli dev-mail              # show the newest development email

Passwords are read from OPENCAMPUS_CLI_PASSWORD if set, otherwise prompted.
"""

import argparse
import getpass
import os
import sys
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import session_factory, set_db_context
from app.models import Institution, Membership, MembershipRole, MembershipStatus, PublicationStatus, User
from app.schemas.auth import PASSWORD_MAX, PASSWORD_MIN
from app.services.auth import normalise_email


def _password() -> str:
    password = os.getenv("OPENCAMPUS_CLI_PASSWORD") or getpass.getpass("Password: ")
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        sys.exit(f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters")
    return password


def _get_or_create_user(db: Session, email: str, name: str, password_hash: str) -> User:
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if user is None:
        user = User(email=normalise_email(email), full_name=name, password_hash=password_hash)
        db.add(user)
        db.flush()
    return user


def _ensure_membership(db: Session, user: User, institution: Institution, role: MembershipRole) -> None:
    set_db_context(db, tenant_id=institution.id)
    membership = db.scalar(
        select(Membership).where(Membership.institution_id == institution.id, Membership.user_id == user.id)
    )
    if membership is None:
        membership = Membership(institution_id=institution.id, user_id=user.id, role=role, status=MembershipStatus.active)
        db.add(membership)
        db.flush()
        from app.models import MembershipEventKind
        from app.services.admin import history

        history.record(db, institution_id=institution.id, membership_id=membership.id, kind=MembershipEventKind.joined,
                       via="cli", actor_user_id=None, to_role=role)
        db.flush()
    set_db_context(db)


def create_platform_admin(email: str, name: str) -> None:
    with session_factory()() as db:
        user = _get_or_create_user(db, email, name, hash_password(_password()))
        user.is_platform_admin = True
        db.commit()
        print(f"Platform admin ready: {user.email}")


# Fictional demo data: reserved .example domains, invented names.
DEMO_INSTITUTIONS = [("aldermoor", "Aldermoor College"), ("halvard", "Halvard Institute of Technology")]
DEMO_USERS = [
    ("maya.okafor@aldermoor.example", "Maya Okafor", [("aldermoor", MembershipRole.student)]),
    ("lena.varga@aldermoor.example", "Lena Varga", [("aldermoor", MembershipRole.faculty)]),
    ("iris.moreau@aldermoor.example", "Iris Moreau", [("aldermoor", MembershipRole.college_admin)]),
    ("tomas.berg@halvard.example", "Tomas Berg", [("halvard", MembershipRole.student)]),
    (
        "sam.achebe@aldermoor.example",
        "Samuel Achebe",
        [("aldermoor", MembershipRole.faculty), ("halvard", MembershipRole.student)],
    ),
]


def seed_demo() -> None:
    password_hash = hash_password(_password())
    with session_factory()() as db:
        institutions: dict[str, Institution] = {}
        for slug, name in DEMO_INSTITUTIONS:
            institution = db.scalar(select(Institution).where(Institution.slug == slug))
            if institution is None:
                institution = Institution(slug=slug, name=name, allow_self_registration=True)
                db.add(institution)
                db.flush()
            institutions[slug] = institution

        for email, name, memberships in DEMO_USERS:
            user = _get_or_create_user(db, email, name, password_hash)
            for slug, role in memberships:
                _ensure_membership(db, user, institutions[slug], role)
        db.commit()

    print("Demo data ready (all accounts share the password you entered):")
    for email, _, memberships in DEMO_USERS:
        print(f"  {email:34} " + ", ".join(f"{role.value}@{slug}" for slug, role in memberships))


def seed_academic_demo(weeks: int = 4) -> None:
    """Fictional academic records for Aldermoor, created through the real
    services (so every validation applies). Safe to re-run: existing rows are
    reused and already-booked sessions are skipped."""
    from datetime import datetime, time, timedelta

    from app.core.errors import ApiError
    from app.models import ClassSession, Course, Enrolment, FacultyAssignment, Room, Subject
    from app.schemas.academic import AssignmentCreate, CourseCreate, EnrolmentCreate, RoomCreate, SessionCreate, SubjectCreate
    from app.services.academic import courses, enrolments, timetable

    year, period = "2026-27", "Semester 1"
    with session_factory()() as db:
        institution = db.scalar(select(Institution).where(Institution.slug == "aldermoor"))
        if institution is None:
            sys.exit("Run seed-demo first (Aldermoor College not found)")
        iid = institution.id
        set_db_context(db, tenant_id=iid)

        def member(email: str) -> Membership:
            return db.scalar(
                select(Membership).join(User, User.id == Membership.user_id).where(Membership.institution_id == iid, User.email == email)
            )

        course = db.scalar(select(Course).where(Course.institution_id == iid, Course.code == "BSC-CS"))
        if course is None:
            course = courses.create_course(db, iid, CourseCreate(
                name="B.Sc. Computer Science", code="BSC-CS", degree_level="bachelor", duration_semesters=6,
                description="Three-year undergraduate programme in computing."))
        if not db.scalar(select(Course.id).where(Course.institution_id == iid, Course.code == "BA-ENG")):
            courses.create_course(db, iid, CourseCreate(
                name="B.A. English Literature", code="BA-ENG", degree_level="bachelor", duration_semesters=6))

        subjects = {}
        for code, name, semester, credits in [
            ("CS101", "Programming Fundamentals", 1, 4), ("CS102", "Discrete Mathematics", 1, 3),
            ("CS103", "Computer Systems", 1, 3), ("CS201", "Data Structures", 2, 4),
        ]:
            subject = db.scalar(select(Subject).where(Subject.institution_id == iid, Subject.course_id == course.id, Subject.code == code))
            subjects[code] = subject or courses.create_subject(
                db, iid, course.id, SubjectCreate(name=name, code=code, semester=semester, credits=credits))

        rooms = {}
        for name, building, capacity in [("Lab 1", "Turing Building", 40), ("Lecture Hall A", "Main Building", 120)]:
            room = db.scalar(select(Room).where(Room.institution_id == iid, Room.name == name, Room.building == building))
            rooms[name] = room or timetable.create_room(db, iid, RoomCreate(name=name, building=building, capacity=capacity))

        def assignment(code: str, email: str) -> uuid.UUID:
            faculty = member(email)
            existing = db.scalar(select(FacultyAssignment.id).where(
                FacultyAssignment.institution_id == iid, FacultyAssignment.subject_id == subjects[code].id,
                FacultyAssignment.faculty_membership_id == faculty.id, FacultyAssignment.status == "active"))
            return existing or timetable.create_assignment(db, iid, AssignmentCreate(
                subject_id=subjects[code].id, faculty_membership_id=faculty.id, academic_year=year, academic_period=period)).id

        lena, sam = "lena.varga@aldermoor.example", "sam.achebe@aldermoor.example"
        plan = {  # weekday -> (start, minutes, subject, faculty, room)
            0: [(time(9), 90, "CS101", lena, "Lecture Hall A"), (time(14), 120, "CS103", sam, "Lab 1")],
            1: [(time(10), 60, "CS102", sam, "Lecture Hall A")],
            2: [(time(9), 120, "CS101", lena, "Lab 1"), (time(13), 60, "CS102", sam, "Lecture Hall A")],
            3: [(time(11), 90, "CS103", sam, "Lecture Hall A")],
            4: [(time(9, 30), 60, "CS101", lena, "Lecture Hall A"), (time(11), 60, "CS102", sam, None)],
        }
        ids = {(code, email): assignment(code, email) for day in plan.values() for _, _, code, email, _ in day}

        maya = member("maya.okafor@aldermoor.example")
        if not db.scalar(select(Enrolment.id).where(Enrolment.institution_id == iid, Enrolment.student_membership_id == maya.id,
                                                    Enrolment.course_id == course.id, Enrolment.status == "active")):
            enrolments.create_enrolment(db, iid, EnrolmentCreate(
                student_membership_id=maya.id, course_id=course.id, academic_year=year, academic_period=period))

        zone = timetable.institution_zone(institution)
        _, monday, _ = timetable.week_window(zone, None)
        created = 0
        for week in range(weeks):
            for weekday, slots in plan.items():
                day = (monday + timedelta(days=7 * week + weekday)).date()
                for start, minutes, code, email, room in slots:
                    start_at = datetime.combine(day, start, tzinfo=zone)
                    try:
                        set_db_context(db, tenant_id=iid)
                        timetable.create_session(db, iid, SessionCreate(
                            faculty_assignment_id=ids[(code, email)], room_id=rooms[room].id if room else None,
                            start_at=start_at, end_at=start_at + timedelta(minutes=minutes)))
                        created += 1
                    except ApiError as exc:
                        if exc.code not in ("room_conflict", "faculty_conflict"):
                            raise
        set_db_context(db, tenant_id=iid)
        total = db.scalar(select(func.count()).select_from(ClassSession).where(ClassSession.institution_id == iid))
        _seed_content(db, institution, member, subjects, course)
        _seed_community_and_activity(db, institution, member, subjects, course, rooms)
    from app.notifications.sweeper import sweep

    sweep()  # deliver any notifications still pending, plus deadline reminders
    print(f"Academic demo data ready for Aldermoor ({zone.key}): {created} new sessions, {total} in total.")


def _seed_content(db: Session, institution: Institution, member, subjects: dict, course) -> None:
    """Resources, an assignment and announcements (M4.4-M4.6), authored
    through the services as the people who would write them. Skips any title
    that already exists."""
    from datetime import timedelta

    from app.api.deps import TenantContext
    from app.core.security import utcnow
    from app.models import Announcement, Assignment, LearningResource, User
    from app.schemas.academic import AnnouncementCreate, AssignmentWorkCreate, ResourceCreate
    from app.services.academic import announcements, coursework, resources

    iid = institution.id

    def as_member(email: str) -> TenantContext:
        membership = member(email)
        set_db_context(db, tenant_id=iid, user_id=membership.user_id)
        return TenantContext(db.get(User, membership.user_id), None, institution, membership)

    def exists(model, title: str) -> bool:
        set_db_context(db, tenant_id=iid)
        return bool(db.scalar(select(model.id).where(model.institution_id == iid, model.title == title)))

    lena = as_member("lena.varga@aldermoor.example")
    cs101 = subjects["CS101"].id
    for item in [
        dict(title="Week 1: values, variables and types", resource_type="note", topic="Week 1",
             body="A variable names a value.\nEvery value has a type that decides what you can do with it."),
        dict(title="The Python tutorial", resource_type="link", topic="Week 1",
             external_url="https://docs.python.org/3/tutorial/", description="Chapters 1-3 before Wednesday."),
    ]:
        if not exists(LearningResource, item["title"]):
            r = resources.create(db, lena, cs101, ResourceCreate(**item))
            resources.set_status(db, as_member("lena.varga@aldermoor.example"), r.id, PublicationStatus.published)

    title = "Problem set 1: expressions"
    if not exists(Assignment, title):
        now = utcnow()
        a = coursework.create(db, as_member("lena.varga@aldermoor.example"), cs101, AssignmentWorkCreate(
            title=title, instructions="Answer questions 1-5 from the week 1 notes. Show your working.",
            available_from=now - timedelta(days=1), due_at=now + timedelta(days=6), late_policy="accept", max_marks=20))
        coursework.set_status(db, as_member("lena.varga@aldermoor.example"), a.id, PublicationStatus.published)

    for email, data in [
        ("iris.moreau@aldermoor.example", AnnouncementCreate(title="Library opens late during exams", body="From next week the library is open until 22:00.", audience="institution", priority="important")),
        ("lena.varga@aldermoor.example", AnnouncementCreate(title="CS101 Wednesday lab moves to Lab 1", body="Same time, Turing Building.", audience="subject", subject_id=cs101)),
    ]:
        if not exists(Announcement, data.title):
            created = announcements.create(db, as_member(email), data)
            announcements.set_status(db, as_member(email), created.id, PublicationStatus.published)


def _seed_community_and_activity(db: Session, institution: Institution, member, subjects: dict, course, rooms: dict) -> None:
    """M7 demo content: communities with discussions, coursework activity and a
    timetable change. Everything goes through the services, so notifications
    and calendar entries come from real events. Skips what already exists."""
    from datetime import timedelta

    from app.api.deps import TenantContext
    from app.core.config import get_settings
    from app.core.security import utcnow
    from app.models import (
        Announcement,
        Assignment,
        ClassSession,
        Community,
        DiscussionThread,
        SessionStatus,
        Submission,
        User,
    )
    from app.schemas.academic import AnnouncementCreate, AssignmentWorkCreate, GradeCreate, SessionUpdate, SubmissionCreate
    from app.schemas.community import CommunityCreate
    from app.services import community
    from app.services.academic import announcements, coursework, timetable

    iid = institution.id
    settings = get_settings()
    iris, lena, sam, maya = ("iris.moreau@aldermoor.example", "lena.varga@aldermoor.example",
                             "sam.achebe@aldermoor.example", "maya.okafor@aldermoor.example")

    def as_member(email: str) -> TenantContext:
        membership = member(email)
        set_db_context(db, tenant_id=iid, user_id=membership.user_id)
        return TenantContext(db.get(User, membership.user_id), None, institution, membership)

    def find(model, column, value):
        set_db_context(db, tenant_id=iid)
        return db.scalar(select(model).where(model.institution_id == iid, column == value))

    # ---- Communities and discussions ----
    spaces = {}
    for email, data in [
        (iris, CommunityCreate(name="Aldermoor Commons", description="Campus-wide questions, events and notices.", kind="institution")),
        (iris, CommunityCreate(name="B.Sc. Computer Science", description="Programme-wide discussion for BSC-CS.", kind="course", course_id=course.id)),
        (lena, CommunityCreate(name="CS101 study room", description="Questions about lectures and problem sets.", kind="subject", subject_id=subjects["CS101"].id)),
    ]:
        existing = find(Community, Community.name, data.name)
        spaces[data.name] = existing.id if existing else community.create_community(db, as_member(email), data).id

    discussions = [
        ("CS101 study room", lena, "Office hours this week", "I'm in Turing 2.14 on Tuesday 15:00-17:00. Bring questions about problem set 1.",
         [(maya, "Will you cover question 4? I'm stuck on operator precedence."), (lena, "Yes. Short version: * binds tighter than +, so 2 + 3 * 4 is 14.")]),
        ("CS101 study room", maya, "Why does my loop never stop?", "My while loop keeps printing the same number. I think I forgot something.",
         [(lena, "Check that the loop variable changes inside the loop. If it never changes, the condition never becomes false."), (maya, "That was it, thanks!")]),
        ("Aldermoor Commons", iris, "Exam timetable is published", "The end-of-semester exam timetable is on the noticeboard and in Announcements. Report clashes by Friday.",
         [(maya, "Is the CS102 exam in the main hall?")]),
        ("B.Sc. Computer Science", sam, "Study groups for Discrete Maths", "Reply here if you'd like to join a weekly study group for CS102.",
         [(maya, "I'm in. Thursday afternoons work for me.")]),
    ]
    for space, author, title, body, replies in discussions:
        if find(DiscussionThread, DiscussionThread.title, title):
            continue
        thread = community.create_thread(db, settings, as_member(author), spaces[space], title, body)
        for who, text_ in replies:
            community.create_reply(db, settings, as_member(who), thread.id, text_)
        if author == lena and title.startswith("Office"):
            community.moderate_thread(db, as_member(lena), thread.id, "pin")

    # ---- Coursework activity: submission, grade, a deadline due tomorrow ----
    ps1 = find(Assignment, Assignment.title, "Problem set 1: expressions")
    maya_m = member(maya)
    set_db_context(db, tenant_id=iid)
    if ps1 and not db.scalar(select(Submission.id).where(Submission.assignment_id == ps1.id, Submission.student_membership_id == maya_m.id)):
        sub = coursework.submit(db, as_member(maya), ps1.id, SubmissionCreate(body="1) 14\n2) 7\n3) True\n4) 2.5\n5) 'abab'"))
        coursework.grade(db, as_member(lena), sub.id, GradeCreate(marks_awarded=17, feedback="Good work. Check question 4: / always returns a float."))
    now = utcnow()
    for email, code, title, due in [
        (lena, "CS101", "Lab report: loops", now + timedelta(hours=20)),
        (sam, "CS102", "Proof exercise: induction", now + timedelta(days=9)),
    ]:
        if not find(Assignment, Assignment.title, title):
            a = coursework.create(db, as_member(email), subjects[code].id, AssignmentWorkCreate(
                title=title, instructions="Details in the week's notes.", available_from=now - timedelta(hours=2), due_at=due, late_policy="accept", max_marks=10))
            coursework.set_status(db, as_member(email), a.id, PublicationStatus.published)

    # ---- An urgent notice (appears in the calendar and as a notification) ----
    title = "Network maintenance on Saturday"
    if not find(Announcement, Announcement.title, title):
        a = announcements.create(db, as_member(iris), AnnouncementCreate(
            title=title, body="Campus Wi-Fi and the portal will be offline 06:00-09:00.", audience="institution", priority="urgent"))
        announcements.set_status(db, as_member(iris), a.id, PublicationStatus.published)

    # ---- Timetable change and cancellation next week ----
    set_db_context(db, tenant_id=iid)
    if not db.scalar(select(ClassSession.id).where(ClassSession.institution_id == iid, ClassSession.status == SessionStatus.cancelled)):
        upcoming = list(db.scalars(select(ClassSession).where(
            ClassSession.institution_id == iid, ClassSession.status == SessionStatus.scheduled,
            ClassSession.start_at > now + timedelta(days=2)).order_by(ClassSession.start_at)))
        iris_user = member(iris).user_id
        by_subject = {}
        for s in upcoming:
            by_subject.setdefault(s.subject_id, s)
        if subjects["CS103"].id in by_subject:
            timetable.cancel_session(db, iid, by_subject[subjects["CS103"].id].id, actor_user_id=iris_user)
        if subjects["CS102"].id in by_subject:
            set_db_context(db, tenant_id=iid)
            timetable.update_session(db, iid, by_subject[subjects["CS102"].id].id, SessionUpdate(room_id=None), actor_user_id=iris_user)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-platform-admin", help="create or promote a platform administrator")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    commands.add_parser("seed-demo", help="create fictional demo institutions and users")
    commands.add_parser("seed-academic-demo", help="create fictional courses, enrolments and a timetable (Aldermoor)")
    commands.add_parser("notifications-sweep", help="process pending notification events and send deadline reminders once")
    commands.add_parser("purge-rate-limits", help="delete expired rate-limit counters")
    commands.add_parser("dev-mail", help="print the newest email from the development sink")
    args = parser.parse_args()

    if args.command == "create-platform-admin":
        create_platform_admin(args.email, args.name)
    elif args.command == "dev-mail":
        from app.core.config import get_settings

        settings = get_settings()
        files = sorted(settings.email_dev_dir.glob("*.eml")) if settings.email_dev_dir.is_dir() else []
        if not files:
            sys.exit(f"No development emails in {settings.email_dev_dir}")
        print(f"# {files[-1]}\n")
        print(files[-1].read_text())
    elif args.command == "purge-rate-limits":
        from app.core.config import get_settings
        from app.services.rate_limit import get_rate_limiter

        print(f"Deleted {get_rate_limiter(get_settings()).purge_expired()} expired rate-limit counters")
    elif args.command == "notifications-sweep":
        from app.notifications.sweeper import sweep

        print(sweep())
    elif args.command == "seed-academic-demo":
        seed_academic_demo()
    else:
        seed_demo()


if __name__ == "__main__":
    main()
