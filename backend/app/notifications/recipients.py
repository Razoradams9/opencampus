"""Who hears about an event. Every rule mirrors the access rule of the
feature itself, so a notification never reveals something the recipient
could not open (a withdrawn student gets no reply snippets, a faculty member
of another subject gets no submission alerts)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import (
    Announcement,
    AnnouncementAudience,
    AssignmentStatus,
    Community,
    CommunityKind,
    Enrolment,
    EnrolmentStatus,
    FacultyAssignment,
    Membership,
    MembershipRole,
    MembershipStatus,
)


@dataclass(frozen=True)
class Recipient:
    user_id: uuid.UUID
    membership_id: uuid.UUID


def _rows(db: Session, query) -> list[Recipient]:
    return [Recipient(u, m) for m, u in db.execute(query)]


def _active(institution_id):
    return select(Membership.id, Membership.user_id).where(Membership.institution_id == institution_id, Membership.status == MembershipStatus.active)


def students_of_course(db: Session, institution_id, course_id, *, year=None, period=None) -> list[Recipient]:
    cond = [Enrolment.institution_id == Membership.institution_id, Enrolment.student_membership_id == Membership.id,
            Enrolment.course_id == course_id, Enrolment.status == EnrolmentStatus.active]
    if year is not None:
        cond += [Enrolment.academic_year == year, Enrolment.academic_period == period]
    return _rows(db, _active(institution_id).where(Membership.role == MembershipRole.student, exists().where(*cond)))


def faculty_of(db: Session, institution_id, *, subject_id=None, course_id=None) -> list[Recipient]:
    cond = [FacultyAssignment.institution_id == Membership.institution_id, FacultyAssignment.faculty_membership_id == Membership.id,
            FacultyAssignment.status == AssignmentStatus.active]
    cond.append(FacultyAssignment.subject_id == subject_id if subject_id else FacultyAssignment.course_id == course_id)
    return _rows(db, _active(institution_id).where(Membership.role == MembershipRole.faculty, exists().where(*cond)))


def everyone(db: Session, institution_id) -> list[Recipient]:
    return _rows(db, _active(institution_id))


def admins(db: Session, institution_id) -> list[Recipient]:
    return _rows(db, _active(institution_id).where(Membership.role == MembershipRole.college_admin))


def announcement_audience(db: Session, a: Announcement) -> list[Recipient]:
    iid = a.institution_id
    if a.audience == AnnouncementAudience.institution:
        return everyone(db, iid)
    if a.audience == AnnouncementAudience.course:
        return students_of_course(db, iid, a.course_id) + faculty_of(db, iid, course_id=a.course_id)
    students = students_of_course(db, iid, a.course_id)
    if a.audience == AnnouncementAudience.subject:
        return students + faculty_of(db, iid, subject_id=a.subject_id)
    return students


def community_members(db: Session, c: Community) -> list[Recipient]:
    iid = c.institution_id
    if c.kind == CommunityKind.institution:
        return everyone(db, iid)
    if c.kind == CommunityKind.course:
        return students_of_course(db, iid, c.course_id) + faculty_of(db, iid, course_id=c.course_id) + admins(db, iid)
    return students_of_course(db, iid, c.course_id) + faculty_of(db, iid, subject_id=c.subject_id) + admins(db, iid)


def only_members_of(candidates: list[Recipient], allowed: list[Recipient]) -> list[Recipient]:
    keep = {r.membership_id for r in allowed}
    return [r for r in candidates if r.membership_id in keep]


