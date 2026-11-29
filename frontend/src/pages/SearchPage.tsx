import { CalendarDays, ClipboardCheck, Library, Megaphone, BookOpen, Search, Sparkles } from "lucide-react";
import { useState } from "react";
import { sourceHref } from "../components/ai/Sources";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { aiApi, type SearchResult } from "../lib/ai/api";
import type { ActiveInstitution } from "../lib/auth/types";
import { Link, navigate, useLocation } from "../lib/router";
import { useApi } from "../lib/useApi";

const KIND = {
  resource: { label: "Resources", icon: Library, tone: "var(--oc-subject-violet)" },
  assignment: { label: "Assignments", icon: ClipboardCheck, tone: "var(--oc-subject-rose)" },
  announcement: { label: "Announcements", icon: Megaphone, tone: "var(--oc-subject-amber)" },
  session: { label: "Classes", icon: CalendarDays, tone: "var(--oc-subject-teal)" },
  subject: { label: "Subjects", icon: BookOpen, tone: "var(--oc-subject-cobalt)" },
} as const;
const ORDER = ["assignment", "session", "announcement", "resource", "subject"] as const;

const EXAMPLES = ["What are my upcoming assignments?", "Notes about recursion", "Classes this week", "Recent announcements"];

function Results({ q }: { q: string }) {
  const res = useApi((signal) => aiApi.search(q, signal), [q]);
  if (res.status === "loading") return <div className="oc-panel"><Loading label="Searching your records…" /></div>;
  if (res.status === "error") return <div className="oc-panel"><LoadError error={res.error} onRetry={res.reload} /></div>;
  const groups = ORDER.map((k) => [k, res.data.results.filter((r) => r.kind === k)] as const).filter(([, items]) => items.length > 0);
  if (groups.length === 0)
    return <div className="oc-panel"><Empty title="Nothing found in your records">Search covers published materials, assignments, announcements and classes you have access to. Try other words, or ask the assistant for a general explanation.</Empty></div>;
  return (
    <div className="space-y-8">
      {groups.map(([kind, items]) => {
        const { label, icon: Icon, tone } = KIND[kind];
        return (
          <section key={kind} aria-labelledby={`r-${kind}`}>
            <h2 id={`r-${kind}`} className="mb-2 flex items-center gap-2 font-display text-xl font-medium">
              <Icon className="size-5" style={{ color: tone }} aria-hidden="true" /> {label} <span className="font-mono text-xs text-ink-subtle">{items.length}</span>
            </h2>
            <ul className="oc-panel">
              {items.map((r: SearchResult) => (
                <li key={r.id} className="border-b border-line last:border-b-0">
                  <Link to={sourceHref(r)} className="oc-reveal block px-5 py-4 transition-colors hover:bg-sunken/60 sm:px-6">
                    <p className="font-medium">{r.title}</p>
                    <p className="font-mono text-[0.6875rem] text-ink-subtle">{[r.subject, r.detail].filter(Boolean).join(" · ")}</p>
                    <p className="mt-1 line-clamp-2 text-sm text-ink-muted">{r.excerpt}</p>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

/** Search the academic records the member may see; hand off to the assistant to discuss them. */
export function SearchPage({ institution }: { institution: ActiveInstitution }) {
  const { search } = useLocation();
  const q = new URLSearchParams(search).get("q") ?? "";
  const [draft, setDraft] = useState(q);
  const go = (value: string) => {
    const v = value.trim();
    if (v.length >= 2) navigate(`/search?q=${encodeURIComponent(v)}`, { replace: true });
  };

  return (
    <div className="space-y-6">
      <header className="flex items-start gap-4">
        <Search className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
        <div>
          <p className="oc-eyebrow">{institution.name}</p>
          <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Search</h1>
        </div>
      </header>
      <form role="search" onSubmit={(e) => { e.preventDefault(); go(draft); }} className="flex flex-wrap gap-2">
        <label htmlFor="academic-search" className="sr-only">Search your academic records</label>
        <input id="academic-search" type="search" minLength={2} maxLength={300} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Notes, assignments, announcements, classes…" className="h-12 min-w-0 flex-1 rounded-xl border border-line-strong bg-surface px-4 text-[0.9375rem] shadow-e1 focus:border-accent focus:outline-none" />
        <button type="submit" className="h-12 rounded-xl bg-accent px-5 text-sm font-semibold text-white shadow-e1 hover:brightness-110">Search</button>
      </form>
      {!q ? (
        <div>
          <p className="oc-eyebrow mb-2">Examples</p>
          <ul className="flex flex-wrap gap-2">
            {EXAMPLES.map((e) => <li key={e}><button type="button" onClick={() => { setDraft(e); go(e); }} className="rounded-full bg-surface px-4 py-2 text-sm shadow-e1 ring-1 ring-line hover:text-accent">{e}</button></li>)}
          </ul>
        </div>
      ) : (
        <>
          <Link to={`/assistant?q=${encodeURIComponent(q)}`} className="inline-flex items-center gap-2 rounded-xl bg-accent-soft px-4 py-2.5 text-sm font-medium text-accent hover:bg-accent hover:text-white">
            <Sparkles className="size-4" aria-hidden="true" /> Ask the assistant about “{q}”
          </Link>
          <Results key={q} q={q} />
        </>
      )}
    </div>
  );
}
