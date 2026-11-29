import { authRequest } from "../auth/session";

const base = "/api/ai";

export type ExplainStyle = "default" | "simpler" | "examples" | "step_by_step";

export interface SourceRef {
  tag: string;
  kind: "resource" | "assignment" | "announcement" | "subject" | "session";
  id: string;
  title: string;
  subject: string | null;
  subject_id: string | null;
  detail: string | null;
  cited: boolean;
}

export interface AIMessage {
  id: string;
  position: number;
  role: "user" | "assistant";
  content: string;
  sources: SourceRef[];
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface SearchResult extends SourceRef {
  excerpt: string;
  rank: number;
}

export interface Recommendation {
  id: string;
  rule: string;
  title: string;
  explanation: string;
  subject_code: string | null;
  subject_id: string | null;
  priority: "high" | "medium" | "low";
  references: { kind: "resource" | "assignment" | "session" | "subject"; id: string; title: string; subject_id: string | null }[];
  created_at: string;
  relevant_until: string | null;
}

export interface StudyOverview {
  generated_at: string;
  counts: Record<"upcoming" | "overdue" | "submitted" | "graded" | "resources" | "sessions_next_7_days", number>;
  tasks: { id: string; title: string; subject_code: string; subject_id: string; due_at: string; state: "upcoming" | "overdue_open" | "overdue_closed" | "submitted" | "graded"; is_late: boolean; marks: number | null; max_marks: number }[];
  sessions: { id: string; subject_code: string; subject_name: string; start_at: string; end_at: string; room: string | null }[];
  subjects: { subject_id: string; code: string; name: string; course_code: string; resources: number; new_resources: number; assignments: number; submitted: number; graded: number; next_session_at: string | null }[];
  recommendations: Recommendation[];
}

export const aiApi = {
  studyOverview: (signal?: AbortSignal) => authRequest<StudyOverview>(`${base}/learning/overview`, { signal }),
  studyPlan: () => authRequest<{ text: string; based_on: string[] }>(`${base}/learning/plan`, { method: "POST" }),
  search: (q: string, signal?: AbortSignal) =>
    authRequest<{ query: string; intents: string[]; results: SearchResult[] }>(`${base}/search?limit=12&q=${encodeURIComponent(q)}`, { signal }),
  status: (signal?: AbortSignal) => authRequest<{ available: boolean }>(`${base}/status`, { signal }),
  conversations: (signal?: AbortSignal) => authRequest<Conversation[]>(`${base}/conversations?limit=200`, { signal }),
  conversation: (id: string, signal?: AbortSignal) =>
    authRequest<Conversation & { messages: AIMessage[] }>(`${base}/conversations/${encodeURIComponent(id)}`, { signal }),
  create: () => authRequest<Conversation>(`${base}/conversations`, { method: "POST", body: {} }),
  remove: (id: string) => authRequest<void>(`${base}/conversations/${encodeURIComponent(id)}`, { method: "DELETE" }),
  send: (id: string, content: string, style: ExplainStyle) =>
    authRequest<{ conversation: Conversation; user_message: AIMessage; assistant_message: AIMessage }>(
      `${base}/conversations/${encodeURIComponent(id)}/messages`,
      { method: "POST", body: { content, style } },
    ),
};
