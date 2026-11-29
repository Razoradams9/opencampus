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

export const aiApi = {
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
