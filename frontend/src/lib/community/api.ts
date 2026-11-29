import { authRequest } from "../auth/session";
import type { CourseRef } from "../academic/types";
import type { Role } from "../auth/types";

const base = "/api/community";

export type CommunityKind = "institution" | "course" | "subject";
export type CommunityStatus = "active" | "locked" | "archived";

export interface Community {
  id: string;
  name: string;
  description: string | null;
  kind: CommunityKind;
  course: CourseRef | null;
  subject: { id: string; code: string; name: string } | null;
  status: CommunityStatus;
  thread_count: number;
  last_activity_at: string | null;
  can_moderate: boolean;
  can_post: boolean;
}

export interface Author {
  membership_id: string;
  full_name: string;
  role: Role;
}

export interface Thread {
  id: string;
  community_id: string;
  title: string | null;
  body: string | null;
  author: Author;
  pinned: boolean;
  locked: boolean;
  archived: boolean;
  removed: boolean;
  edited_at: string | null;
  reply_count: number;
  last_activity_at: string;
  created_at: string;
  is_author: boolean;
}

export interface Reply {
  id: string;
  thread_id: string;
  body: string | null;
  author: Author;
  removed: boolean;
  removed_by_moderator: boolean;
  edited_at: string | null;
  created_at: string;
  is_author: boolean;
}

export interface ThreadDetail extends Thread {
  community: Community;
  replies: Reply[];
  can_reply: boolean;
  can_moderate: boolean;
}

export const communityApi = {
  list: (includeArchived: boolean, signal?: AbortSignal) => authRequest<Community[]>(`${base}/communities${includeArchived ? "?include_archived=true" : ""}`, { signal }),
  get: (id: string, signal?: AbortSignal) => authRequest<Community>(`${base}/communities/${id}`, { signal }),
  create: (body: { name: string; description: string | null; kind: CommunityKind; course_id?: string; subject_id?: string }) =>
    authRequest<Community>(`${base}/communities`, { method: "POST", body }),
  setStatus: (id: string, action: "lock" | "unlock" | "archive" | "restore") => authRequest<Community>(`${base}/communities/${id}/${action}`, { method: "POST" }),
  threads: (id: string, signal?: AbortSignal) => authRequest<Thread[]>(`${base}/communities/${id}/threads?limit=200`, { signal }),
  createThread: (id: string, title: string, body: string) => authRequest<ThreadDetail>(`${base}/communities/${id}/threads`, { method: "POST", body: { title, body } }),
  thread: (id: string, signal?: AbortSignal) => authRequest<ThreadDetail>(`${base}/threads/${id}`, { signal }),
  editThread: (id: string, body: { title?: string; body?: string }) => authRequest<ThreadDetail>(`${base}/threads/${id}`, { method: "PATCH", body }),
  moderate: (id: string, action: "pin" | "unpin" | "lock" | "unlock" | "archive" | "unarchive") =>
    authRequest<ThreadDetail>(`${base}/threads/${id}/moderate`, { method: "POST", body: { action } }),
  removeThread: (id: string) => authRequest<ThreadDetail>(`${base}/threads/${id}/remove`, { method: "POST" }),
  reply: (id: string, body: string) => authRequest<Reply>(`${base}/threads/${id}/replies`, { method: "POST", body: { body } }),
  editReply: (id: string, body: string) => authRequest<Reply>(`${base}/replies/${id}`, { method: "PATCH", body: { body } }),
  removeReply: (id: string) => authRequest<Reply>(`${base}/replies/${id}/remove`, { method: "POST" }),
};
