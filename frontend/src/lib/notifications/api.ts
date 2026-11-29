import { authRequest } from "../auth/session";

const base = "/api/notifications";

export type NotificationKind =
  | "announcement_published"
  | "assignment_published"
  | "assignment_due_soon"
  | "submission_received"
  | "submission_graded"
  | "session_changed"
  | "session_cancelled"
  | "community_thread"
  | "community_reply"
  | "membership_changed";

export interface AppNotification {
  id: string;
  kind: NotificationKind;
  category: string | null;
  title: string;
  message: string;
  ref_kind: "announcement" | "assignment" | "session" | "thread" | null;
  ref_id: string | null;
  read: boolean;
  created_at: string;
}

export interface Preferences {
  announcements: boolean;
  assignments: boolean;
  assignment_reminders: boolean;
  timetable: boolean;
  community: boolean;
  essential: string[];
}

export type PreferenceKey = Exclude<keyof Preferences, "essential">;

export const notificationsApi = {
  list: (opts: { unreadOnly?: boolean; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    authRequest<AppNotification[]>(`${base}?limit=${opts.limit ?? 50}&offset=${opts.offset ?? 0}${opts.unreadOnly ? "&unread_only=true" : ""}`, { signal }),
  unread: (signal?: AbortSignal) => authRequest<{ unread: number }>(`${base}/unread-count`, { signal }),
  markRead: (id: string) => authRequest<AppNotification>(`${base}/${id}/read`, { method: "POST" }),
  markAll: () => authRequest<{ unread: number }>(`${base}/read-all`, { method: "POST" }),
  preferences: (signal?: AbortSignal) => authRequest<Preferences>(`${base}/preferences`, { signal }),
  savePreferences: (body: Partial<Record<PreferenceKey, boolean>>) => authRequest<Preferences>(`${base}/preferences`, { method: "PUT", body }),
};

/** Where a notification leads. Null when there is nothing to open. */
export function hrefFor(n: AppNotification): string | null {
  switch (n.ref_kind) {
    case "announcement":
      return "/announcements";
    case "assignment":
      return `/assignments?id=${n.ref_id}`;
    case "session":
      return "/timetable";
    case "thread":
      return `/community?t=${n.ref_id}`;
    default:
      return null;
  }
}

export const KIND_LABEL: Record<NotificationKind, string> = {
  announcement_published: "Announcement",
  assignment_published: "Assignment",
  assignment_due_soon: "Due soon",
  submission_received: "Submission",
  submission_graded: "Graded",
  session_changed: "Timetable",
  session_cancelled: "Cancelled",
  community_thread: "Community",
  community_reply: "Reply",
  membership_changed: "Account",
};

/** Notifies listeners (bell, page) that read state changed elsewhere. */
export const NOTIFICATIONS_CHANGED = "oc:notifications-changed";
export const announceChange = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));

export function ago(iso: string): string {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "now";
  if (mins < 60) return `${mins}m`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.round(hours / 24);
  return days < 7 ? `${days}d` : new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
