import { ArrowUp, Loader2, MessageSquarePlus, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Prose } from "../components/ai/Prose";
import { SourceList } from "../components/ai/Sources";
import { FormError } from "../components/auth/FormControls";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { ApiError } from "../lib/api";
import { aiApi, type AIMessage, type ExplainStyle } from "../lib/ai/api";
import { loadMySubjects } from "../lib/academic/mySubjects";
import type { ActiveInstitution } from "../lib/auth/types";
import { navigate, useLocation } from "../lib/router";
import { useApi } from "../lib/useApi";

const STYLES: { id: ExplainStyle; label: string }[] = [
  { id: "default", label: "Explain" },
  { id: "simpler", label: "Simpler" },
  { id: "examples", label: "With examples" },
  { id: "step_by_step", label: "Step by step" },
];

function Turn({ m }: { m: AIMessage }) {
  const [active, setActive] = useState<string | null>(null);
  const known = useMemo(() => new Set(m.sources.map((s) => s.tag)), [m.sources]);
  if (m.role === "user")
    return (
      <div className="oc-reveal border-l-2 border-ink/80 pl-4">
        <p className="oc-eyebrow mb-1">You asked</p>
        <p className="font-display text-xl leading-snug font-medium whitespace-pre-wrap">{m.content}</p>
      </div>
    );
  return (
    <article className="oc-reveal rounded-2xl bg-surface px-5 py-5 shadow-e1 ring-1 ring-line sm:px-6">
      <p className="oc-eyebrow mb-2 flex items-center gap-1.5 text-accent"><Sparkles className="size-3.5" aria-hidden="true" /> Assistant</p>
      <Prose
        text={m.content}
        knownSources={known}
        onSource={(tag) => {
          setActive(tag);
          document.getElementById(`src-${tag}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }}
      />
      <SourceList sources={m.sources} active={active} />
    </article>
  );
}

function Suggestions({ role, onPick }: { role: ActiveInstitution["role"]; onPick: (q: string) => void }) {
  const subjects = useApi((signal) => loadMySubjects(role, signal), [role]);
  const first = subjects.status === "ready" ? subjects.data[0]?.subject : undefined;
  const prompts = [
    first ? `Explain the key ideas of ${first.name} (${first.code}) simply` : "Explain a difficult topic from my course simply",
    "What are my upcoming assignments?",
    first ? `Find the notes for ${first.code}` : "Find my latest course notes",
    "What did my teachers announce recently?",
  ];
  return (
    <div>
      <p className="oc-eyebrow mb-2">Try asking</p>
      <ul className="grid gap-2 sm:grid-cols-2">
        {prompts.map((p) => (
          <li key={p}>
            <button type="button" onClick={() => onPick(p)} className="w-full rounded-xl bg-surface px-4 py-3 text-left text-sm shadow-e1 ring-1 ring-line transition-colors hover:text-accent hover:ring-accent/30">
              {p}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Conversation({ id, role, available, initialQuestion, onChanged }: {
  id: string;
  role: ActiveInstitution["role"];
  available: boolean;
  initialQuestion: string;
  onChanged: () => void;
}) {
  const data = useApi((signal) => aiApi.conversation(id, signal), [id]);
  const [messages, setMessages] = useState<AIMessage[] | null>(null);
  const [draft, setDraft] = useState(initialQuestion);
  const [style, setStyle] = useState<ExplainStyle>("default");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const list = messages ?? (data.status === "ready" ? data.data.messages : []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [list.length, pending]);

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || pending) return;
    setError(null);
    setPending(q);
    try {
      const ex = await aiApi.send(id, q, style);
      setMessages([...list, ex.user_message, ex.assistant_message]);
      setDraft("");
      onChanged();
    } catch (e) {
      // Nothing was saved: keep the question in the box so it can be retried.
      setDraft(q);
      setError(e instanceof ApiError ? e.message : "The assistant could not answer.");
    } finally {
      setPending(null);
    }
  };

  if (data.status === "loading") return <Loading label="Loading conversation…" />;
  if (data.status === "error") return <LoadError error={data.error} onRetry={data.reload} />;

  return (
    <div className="flex min-h-[60dvh] flex-col">
      <div className="flex-1 space-y-6 pb-6" aria-live="polite">
        {list.length === 0 && !pending && <Suggestions role={role} onPick={(q) => available && void send(q)} />}
        {list.map((m) => <Turn key={m.id} m={m} />)}
        {pending && (
          <>
            <div className="border-l-2 border-ink/80 pl-4 opacity-70">
              <p className="oc-eyebrow mb-1">You asked</p>
              <p className="font-display text-xl leading-snug font-medium whitespace-pre-wrap">{pending}</p>
            </div>
            <p role="status" className="flex items-center gap-2 text-sm text-ink-subtle"><Loader2 className="size-4 animate-spin" aria-hidden="true" /> Thinking about your question…</p>
          </>
        )}
        <div ref={endRef} />
      </div>
      <form
        onSubmit={(e) => { e.preventDefault(); void send(draft); }}
        className="sticky bottom-24 z-10 rounded-2xl bg-surface p-3 shadow-e3 ring-1 ring-line lg:bottom-4"
        aria-label="Ask the assistant"
      >
        <div className="mb-2 flex flex-wrap gap-1.5" role="radiogroup" aria-label="Explanation style">
          {STYLES.map((s) => (
            <button key={s.id} type="button" role="radio" aria-checked={style === s.id} onClick={() => setStyle(s.id)} className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${style === s.id ? "bg-accent text-white" : "bg-sunken text-ink-muted hover:text-ink"}`}>
              {s.label}
            </button>
          ))}
        </div>
        <div className="flex items-end gap-2">
          <label htmlFor="ai-input" className="sr-only">Your question</label>
          <textarea
            id="ai-input"
            rows={2}
            maxLength={4000}
            value={draft}
            disabled={!available}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(draft); } }}
            placeholder={available ? "Ask about a topic, your subjects, deadlines…" : "The assistant is not available"}
            className="min-h-12 flex-1 resize-none rounded-xl border border-line-strong bg-surface px-3 py-2.5 text-[0.9375rem] focus:border-accent focus:outline-none disabled:opacity-60"
          />
          <button type="submit" disabled={!available || !draft.trim() || !!pending} aria-label="Send" className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent text-white shadow-e1 hover:brightness-110 disabled:opacity-40">
            {pending ? <Loader2 className="size-5 animate-spin" aria-hidden="true" /> : <ArrowUp className="size-5" aria-hidden="true" />}
          </button>
        </div>
        {error && <div className="mt-2"><FormError message={error} /></div>}
        <p className="mt-2 px-1 text-[0.6875rem] text-ink-subtle">Answers can be wrong. Check important details against your course materials.</p>
      </form>
    </div>
  );
}

/** The academic assistant: conversations on the left, the dialogue on the right. */
export function AssistantPage({ institution }: { institution: ActiveInstitution }) {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const selected = params.get("c");
  const askParam = params.get("q") ?? "";
  const status = useApi((signal) => aiApi.status(signal), []);
  const convs = useApi((signal) => aiApi.conversations(signal), []);
  const [busy, setBusy] = useState(false);
  const available = status.status === "ready" && status.data.available;

  const start = async (question = "") => {
    setBusy(true);
    try {
      const c = await aiApi.create();
      convs.reload();
      navigate(`/assistant?c=${c.id}${question ? `&q=${encodeURIComponent(question)}` : ""}`, { replace: true });
    } finally {
      setBusy(false);
    }
  };

  // Arriving with ?q= (e.g. from Search) and no conversation: start one.
  useEffect(() => {
    if (askParam && !selected && available) void start(askParam);
  }, [askParam, selected, available]);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-start gap-4">
          <Sparkles className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
          <div>
            <p className="oc-eyebrow">{institution.name}</p>
            <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Assistant</h1>
          </div>
        </div>
        <button type="button" onClick={() => void start()} disabled={busy} className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent px-4 text-sm font-semibold text-white shadow-e1 hover:brightness-110 disabled:opacity-60">
          <MessageSquarePlus className="size-4" aria-hidden="true" /> New conversation
        </button>
      </header>

      {status.status === "ready" && !available && (
        <div className="rounded-2xl bg-pending-soft px-5 py-4 text-sm text-pending">
          <p className="font-semibold">The assistant isn't set up on this OpenCampus yet.</p>
          <p className="mt-1">An administrator needs to configure an AI provider. Search and your study plan still work without it.</p>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)] lg:gap-8">
        <nav aria-label="Conversations" className={`min-w-0 ${selected ? "max-lg:hidden" : ""}`}>
          {convs.status === "loading" && <Loading label="Loading…" />}
          {convs.status === "error" && <LoadError error={convs.error} onRetry={convs.reload} />}
          {convs.status === "ready" && convs.data.length === 0 && <p className="px-1 text-sm text-ink-subtle">No conversations yet.</p>}
          <ul className="space-y-1">
            {convs.status === "ready" && convs.data.map((c) => (
              <li key={c.id} className="group flex items-center gap-1">
                <button type="button" onClick={() => navigate(`/assistant?c=${c.id}`, { replace: true })} aria-current={c.id === selected ? "true" : undefined} className={`min-w-0 flex-1 rounded-xl px-3 py-2.5 text-left transition-colors ${c.id === selected ? "bg-surface shadow-e1 ring-1 ring-accent/20" : "hover:bg-surface/70"}`}>
                  <span className="block truncate text-sm font-medium">{c.title}</span>
                  <span className="block font-mono text-[0.6875rem] text-ink-subtle">{new Date(c.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })} · {(c.message_count / 2) | 0} {((c.message_count / 2) | 0) === 1 ? "question" : "questions"}</span>
                </button>
                <button type="button" aria-label={`Delete ${c.title}`} onClick={async () => {
                  if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
                  await aiApi.remove(c.id);
                  if (c.id === selected) navigate("/assistant", { replace: true });
                  convs.reload();
                }} className="rounded-lg p-2 text-ink-subtle opacity-60 hover:bg-danger-soft hover:text-danger group-hover:opacity-100 focus:opacity-100">
                  <Trash2 className="size-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <section className={`min-w-0 ${selected ? "" : "max-lg:hidden"}`} aria-label="Conversation">
          {selected ? (
            <>
              <button type="button" onClick={() => navigate("/assistant", { replace: true })} className="mb-3 text-sm font-medium text-accent lg:hidden">← All conversations</button>
              <Conversation key={selected} id={selected} role={institution.role} available={available} initialQuestion={askParam} onChanged={convs.reload} />
            </>
          ) : (
            <div className="oc-panel"><Empty title="Start a conversation">Ask about topics in your subjects, upcoming work or recent announcements. Answers that use your OpenCampus records show their sources.</Empty></div>
          )}
        </section>
      </div>
    </div>
  );
}
