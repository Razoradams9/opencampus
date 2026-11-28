"""Institution settings and the operational overview (M5.1).

Every figure is computed from live rows of the active institution. The
explicit institution_id filters are the control; RLS on tenant-owned tables
is the backstop.
"""

from datetime import timedelta

from sqlalchemy import and_, distinct, exists, func, select
from sqlalchemy.orm import Session, aliased

from app.api.deps import TenantContext
from app.core.security import utcnow
from app.models import (
    AcademicStatus,
    Announcement,
    Assignment,
    AssignmentStatus,
    ClassSession,
    Course,
    Enrolment,
    EnrolmentStatus,
    FacultyAssignment,
    Institution,
    Membership,
    MembershipRole,
    MembershipStatus,
    PublicationStatus,
    SessionStatus,
    Subject,
    Submission,
    SubmissionGrade,
)
from app.schemas.admin import (
    AcademicStats,
    AnnouncementItem,
    CourseworkStats,
    DeadlineItem,
    InstitutionOverview,
    InstitutionSettingsOut,
    InstitutionSettingsUpdate,
    PeopleStats,
)
from app.services.academic.timetable import institution_zone, week_window

UPCOMING_DAYS = 14


def settings_out(institution: Institution) -> InstitutionSettingsOut:
    return InstitutionSettingsOut.model_validate(institution, from_attributes=True)


def get_settings(db: Session, tenant: TenantContext) -> InstitutionSettingsOut:
    return settings_out(tenant.institution)


def update_settings(db: Session, tenant: TenantContext, data: InstitutionSettingsUpdate) -> InstitutionSettingsOut:
    institution = db.scalar(select(Institution).where(Institution.id == tenant.institution_id).with_for_update())
    for name, value in data.changes().items():
        setattr(institution, name, str(value) if name == "contact_email" and value else value)
    db.flush()
    db.commit()
    return settings_out(institution)


def _count(db: Session, model, *conditions) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def overview(db: Session, tenant: TenantContext) -> InstitutionOverview:
    iid = tenant.institution_id
    now = utcnow()

    role_counts = dict(
        db.execute(
            select(Membership.role, func.count())
            .where(Membership.institution_id == iid, Membership.status == MembershipStatus.active)
            .group_by(Membership.role)
        ).all()
    )
    people = PeopleStats(
        students=role_counts.get(MembershipRole.student, 0),
        faculty=role_counts.get(MembershipRole.faculty, 0),
        admins=role_counts.get(MembershipRole.college_admin, 0),
        suspended=_count(db, Membership, Membership.institution_id == iid, Membership.status == MembershipStatus.suspended),
    )

    zone = institution_zone(tenant.institution)
    _, week_start, week_end = week_window(zone, None)
    academics = AcademicStats(
        active_courses=_count(db, Course, Course.institution_id == iid, Course.status == AcademicStatus.active),
        active_subjects=_count(
            db,
            Subject,
            Subject.institution_id == iid,
            Subject.status == AcademicStatus.active,
            exists().where(Course.institution_id == iid, Course.id == Subject.course_id, Course.status == AcademicStatus.active),
        ),
        active_enrolments=_count(db, Enrolment, Enrolment.institution_id == iid, Enrolment.status == EnrolmentStatus.active),
        active_faculty_assignments=_count(
            db, FacultyAssignment, FacultyAssignment.institution_id == iid, FacultyAssignment.status == AssignmentStatus.active
        ),
        sessions_this_week=_count(
            db,
            ClassSession,
            ClassSession.institution_id == iid,
            ClassSession.status == SessionStatus.scheduled,
            ClassSession.start_at < week_end,
            ClassSession.end_at > week_start,
        ),
    )

    # Pending = each student's latest attempt with no grade yet, on live or archived work.
    newer = aliased(Submission)
    latest_ungraded = and_(
        Submission.institution_id == iid,
        ~exists().where(
            newer.institution_id == Submission.institution_id,
            newer.assignment_id == Submission.assignment_id,
            newer.student_membership_id == Submission.student_membership_id,
            newer.attempt > Submission.attempt,
        ),
        ~exists().where(SubmissionGrade.institution_id == Submission.institution_id, SubmissionGrade.submission_id == Submission.id),
    )
    upcoming = and_(
        Assignment.institution_id == iid,
        Assignment.status == PublicationStatus.published,
        Assignment.due_at > now,
        Assignment.due_at <= now + timedelta(days=UPCOMING_DAYS),
    )
    coursework = CourseworkStats(
        upcoming_assignments=_count(db, Assignment, upcoming),
        pending_submissions=_count(db, Submission, latest_ungraded),
        submissions_last_7_days=_count(db, Submission, Submission.institution_id == iid, Submission.submitted_at > now - timedelta(days=7)),
    )

    submitted = (
        select(func.count(distinct(Submission.student_membership_id)))
        .where(Submission.institution_id == Assignment.institution_id, Submission.assignment_id == Assignment.id)
        .scalar_subquery()
    )
    enrolled = (
        select(func.count())
        .select_from(Enrolment)
        .where(Enrolment.institution_id == Assignment.institution_id, Enrolment.course_id == Assignment.course_id, Enrolment.status == EnrolmentStatus.active)
        .scalar_subquery()
    )
    deadlines = [
        DeadlineItem(
            id=a.id, title=a.title, subject_code=subject_code, course_code=course_code, due_at=a.due_at,
            submitted_students=sub_count, enrolled_students=enr_count,
        )
        for a, subject_code, course_code, sub_count, enr_count in db.execute(
            select(Assignment, Subject.code, Course.code, submitted, enrolled)
            .join(Subject, and_(Subject.institution_id == Assignment.institution_id, Subject.id == Assignment.subject_id))
            .join(Course, and_(Course.institution_id == Assignment.institution_id, Course.id == Assignment.course_id))
            .where(upcoming)
            .order_by(Assignment.due_at, Assignment.id)
            .limit(6)
        )
    ]

    TargetCourse, TargetSubject = aliased(Course), aliased(Subject)
    announcements = [
        AnnouncementItem(
            id=a.id, title=a.title, priority=a.priority, audience=a.audience,
            target_code=subject_code or course_code, published_at=a.published_at,
        )
        for a, course_code, subject_code in db.execute(
            select(Announcement, TargetCourse.code, TargetSubject.code)
            .outerjoin(TargetCourse, and_(TargetCourse.institution_id == Announcement.institution_id, TargetCourse.id == Announcement.course_id))
            .outerjoin(TargetSubject, and_(TargetSubject.institution_id == Announcement.institution_id, TargetSubject.id == Announcement.subject_id))
            .where(Announcement.institution_id == iid, Announcement.status == PublicationStatus.published, Announcement.published_at <= now)
            .order_by(Announcement.published_at.desc(), Announcement.id)
            .limit(5)
        )
    ]

    return InstitutionOverview(
        institution=settings_out(tenant.institution),
        people=people,
        academics=academics,
        coursework=coursework,
        upcoming_deadlines=deadlines,
        recent_announcements=announcements,
        generated_at=now,
    )
