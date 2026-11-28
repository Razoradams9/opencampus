import { authRequest } from "../auth/session";
import type { ClassSession, Course, DegreeLevel, Enrolment, EnrolmentStatus, FacultyAssignment, Subject, TimetableWeek } from "../academic/types";

const base = "/api/academic";
const qs = (params: Record<string, string | undefined | null>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : "";
};

export interface CourseInput {
  name: string;
  code: string;
  description: string | null;
  degree_level: DegreeLevel;
  duration_semesters: number;
}

export interface SubjectInput {
  name: string;
  code: string;
  description: string | null;
  semester: number;
  credits: number;
}

export interface Room {
  id: string;
  name: string;
  building: string;
  capacity: number | null;
  status: "active" | "archived";
}

/** Admin calls on the existing academic API (no separate admin backend). */
export const academicAdmin = {
  courses: (signal?: AbortSignal) => authRequest<Course[]>(`${base}/courses?limit=500`, { signal }),
  createCourse: (body: CourseInput) => authRequest<Course>(`${base}/courses`, { method: "POST", body }),
  updateCourse: (id: string, body: Partial<CourseInput>) => authRequest<Course>(`${base}/courses/${id}`, { method: "PATCH", body }),
  setCourseStatus: (id: string, action: "archive" | "restore") => authRequest<Course>(`${base}/courses/${id}/${action}`, { method: "POST" }),
  subjects: (courseId: string, signal?: AbortSignal) => authRequest<Subject[]>(`${base}/courses/${courseId}/subjects`, { signal }),
  createSubject: (courseId: string, body: SubjectInput) => authRequest<Subject>(`${base}/courses/${courseId}/subjects`, { method: "POST", body }),
  updateSubject: (id: string, body: Partial<SubjectInput>) => authRequest<Subject>(`${base}/subjects/${id}`, { method: "PATCH", body }),
  setSubjectStatus: (id: string, action: "archive" | "restore") => authRequest<Subject>(`${base}/subjects/${id}/${action}`, { method: "POST" }),

  enrolments: (f: { course_id?: string; academic_year?: string; academic_period?: string; status?: string; student_membership_id?: string }, signal?: AbortSignal) =>
    authRequest<Enrolment[]>(`${base}/enrolments${qs({ ...f, limit: "500" })}`, { signal }),
  enrol: (body: { student_membership_id: string; course_id: string; academic_year: string; academic_period: string }) =>
    authRequest<Enrolment>(`${base}/enrolments`, { method: "POST", body }),
  setEnrolmentStatus: (id: string, status: EnrolmentStatus) => authRequest<Enrolment>(`${base}/enrolments/${id}`, { method: "PATCH", body: { status } }),

  assignments: (f: { faculty_membership_id?: string; course_id?: string; status?: string }, signal?: AbortSignal) =>
    authRequest<FacultyAssignment[]>(`${base}/faculty-assignments${qs({ ...f, limit: "500" })}`, { signal }),
  assign: (body: { subject_id: string; faculty_membership_id: string; academic_year: string; academic_period: string }) =>
    authRequest<FacultyAssignment>(`${base}/faculty-assignments`, { method: "POST", body }),
  endAssignment: (id: string) => authRequest<FacultyAssignment>(`${base}/faculty-assignments/${id}/end`, { method: "POST" }),

  rooms: (signal?: AbortSignal) => authRequest<Room[]>(`${base}/rooms`, { signal }),
  createRoom: (body: { name: string; building: string; capacity: number | null }) => authRequest<Room>(`${base}/rooms`, { method: "POST", body }),

  week: (f: { week?: string | null; course_id?: string; subject_id?: string; room_id?: string; faculty_membership_id?: string }, signal?: AbortSignal) =>
    authRequest<TimetableWeek>(`${base}/timetable${qs(f as Record<string, string>)}`, { signal }),
  createSession: (body: { faculty_assignment_id: string; room_id: string | null; start_at: string; end_at: string }) =>
    authRequest<ClassSession>(`${base}/timetable/sessions`, { method: "POST", body }),
  updateSession: (id: string, body: Partial<{ faculty_assignment_id: string; room_id: string | null; start_at: string; end_at: string }>) =>
    authRequest<ClassSession>(`${base}/timetable/sessions/${id}`, { method: "PATCH", body }),
  cancelSession: (id: string) => authRequest<ClassSession>(`${base}/timetable/sessions/${id}/cancel`, { method: "POST" }),
};

/** Offset (ms) of `timeZone` from UTC at a given instant. */
function offsetAt(instant: number, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(instant));
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  return Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second")) - instant;
}

/**
 * Wall-clock date + time in `timeZone` (the institution's) -> UTC ISO string.
 * Two passes settle the offset across DST changes.
 */
export function zonedToUtc(date: string, time: string, timeZone: string): string {
  const [y, m, d] = date.split("-").map(Number);
  const [h, mi] = time.split(":").map(Number);
  const wall = Date.UTC(y, m - 1, d, h, mi);
  let instant = wall - offsetAt(wall, timeZone);
  instant = wall - offsetAt(instant, timeZone);
  return new Date(instant).toISOString();
}

/** UTC ISO -> { date: YYYY-MM-DD, time: HH:MM } in `timeZone`. */
export function utcToZoned(iso: string, timeZone: string): { date: string; time: string } {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(iso));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return { date: `${get("year")}-${get("month")}-${get("day")}`, time: `${get("hour")}:${get("minute")}` };
}
