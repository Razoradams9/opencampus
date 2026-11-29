import { authRequest } from "../auth/session";

export type EventKind = "class" | "deadline" | "announcement";

export interface CalendarEvent {
  uid: string;
  kind: EventKind;
  source_id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  all_day: boolean;
  local_date: string;
  status: "scheduled" | "cancelled";
  subject: { id: string; code: string; name: string } | null;
  course: { id: string; code: string; name: string } | null;
  location: string | null;
  detail: string | null;
  link: string | null;
  updated_at: string;
}

export interface CalendarData {
  timezone: string;
  scope: "personal" | "institution";
  range_start: string;
  range_end: string;
  events: CalendarEvent[];
}

export interface FeedStatus {
  active: boolean;
  hint: string | null;
  created_at: string | null;
  last_used_at: string | null;
}

export interface FeedCreated extends FeedStatus {
  token: string;
  path: string;
}

export interface CalendarQuery {
  start: string;
  end: string;
  kinds: EventKind[];
  subjectId?: string;
  courseId?: string;
  institution?: boolean;
}

function qs(q: CalendarQuery): string {
  const p = new URLSearchParams({ start: q.start, end: q.end, kinds: q.kinds.join(",") });
  if (q.subjectId) p.set("subject_id", q.subjectId);
  if (q.courseId) p.set("course_id", q.courseId);
  if (q.institution) p.set("scope", "institution");
  return p.toString();
}

export const calendarApi = {
  events: (q: CalendarQuery, signal?: AbortSignal) => authRequest<CalendarData>(`/api/calendar/events?${qs(q)}`, { signal }),
  exportIcs: (q: CalendarQuery) => authRequest<string>(`/api/calendar/export.ics?${qs(q)}`, { responseType: "text", headers: { Accept: "text/calendar" } }),
  feed: (signal?: AbortSignal) => authRequest<FeedStatus>("/api/calendar/feed", { signal }),
  rotateFeed: () => authRequest<FeedCreated>("/api/calendar/feed", { method: "POST" }),
  revokeFeed: () => authRequest<FeedStatus>("/api/calendar/feed", { method: "DELETE" }),
};

export const KIND_META: Record<EventKind, { label: string; plural: string; color: string }> = {
  class: { label: "Class", plural: "Classes", color: "var(--oc-accent)" },
  deadline: { label: "Deadline", plural: "Deadlines", color: "var(--oc-subject-rose)" },
  announcement: { label: "Notice", plural: "Notices", color: "var(--oc-subject-amber)" },
};
