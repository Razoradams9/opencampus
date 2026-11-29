import { CalendarDays, ClipboardCheck, Library, Megaphone, BookOpen } from "lucide-react";
import type { SourceRef } from "../../lib/ai/api";
import { Link } from "../../lib/router";

const KIND = {
  resource: { label: "Resource", icon: Library },
  assignment: { label: "Assignment", icon: ClipboardCheck },
  announcement: { label: "Announcement", icon: Megaphone },
  subject: { label: "Subject", icon: BookOpen },
  session: { label: "Class", icon: CalendarDays },
} as const;

/** Where a source lives in OpenCampus. */
export function sourceHref(s: SourceRef): string {
  switch (s.kind) {
    case "resource":
      return s.subject_id ? `/learning?subject=${s.subject_id}` : "/learning";
    case "assignment":
      return `/assignments?id=${s.id}`;
    case "announcement":
      return "/announcements";
    case "subject":
      return `/learning?subject=${s.id}`;
    default:
      return "/timetable";
  }
}

export function SourceItem({ s, highlighted = false }: { s: SourceRef; highlighted?: boolean }) {
  const { label, icon: Icon } = KIND[s.kind];
  return (
    <Link
      to={sourceHref(s)}
      id={`src-${s.tag}`}
      className={`flex items-start gap-3 rounded-xl px-3 py-2.5 transition-colors ${highlighted ? "bg-accent-soft ring-1 ring-accent/30" : "hover:bg-sunken/70"}`}
    >
      <span className="mt-0.5 rounded bg-accent-soft px-1.5 font-mono text-[0.6875rem] font-semibold text-accent">{s.tag}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">{s.title}</span>
        <span className="flex items-center gap-1.5 text-xs text-ink-subtle">
          <Icon className="size-3" aria-hidden="true" /> {label}
          {s.subject ? ` · ${s.subject}` : ""}
          {s.detail ? ` · ${s.detail}` : ""}
        </span>
      </span>
    </Link>
  );
}

/** Records behind an answer. Only cited ones are "used"; the rest were consulted. */
export function SourceList({ sources, active }: { sources: SourceRef[]; active?: string | null }) {
  if (sources.length === 0) return null;
  const cited = sources.filter((s) => s.cited);
  const consulted = sources.filter((s) => !s.cited);
  return (
    <div className="mt-4 space-y-3 border-t border-line pt-3">
      {cited.length > 0 && (
        <div>
          <p className="oc-eyebrow mb-1">From your OpenCampus records</p>
          <ul>{cited.map((s) => <li key={s.tag}><SourceItem s={s} highlighted={active === s.tag} /></li>)}</ul>
        </div>
      )}
      {consulted.length > 0 && (
        <details>
          <summary className="cursor-pointer text-xs font-medium text-ink-subtle">Also consulted ({consulted.length})</summary>
          <ul className="mt-1">{consulted.map((s) => <li key={s.tag}><SourceItem s={s} /></li>)}</ul>
        </details>
      )}
    </div>
  );
}
