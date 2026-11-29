import { CalendarDays, Compass, Loader2, Sparkles } from "lucide-react";
import { useState } from "react";
import { Prose } from "../components/ai/Prose";
import { FormError } from "../components/auth/FormControls";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { SectionHeading } from "../components/ui/SectionHeading";
import { SubjectMark } from "../components/ui/SubjectMark";
import { ApiError } from "../lib/api";
import { aiApi, type Recommendation, type StudyOverview } from "../lib/ai/api";
import { formatDateTime, relativeDeadline } from "../lib/academic/deadlines";
import { toneFor } from "../lib/academic/format";
import type { ActiveInstitution } from "../lib/auth/types";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";

const PRIORITY = {
  high: { label: "Do first", bar: "var(--oc-danger)", chip: "bg-danger-soft text-danger" },
  medium: { label: "This week", bar: "var(--oc-subject-amber)", chip: "bg-pending-soft text-pending" },
  low: { label: "When you can", bar: "var(--oc-line-strong)", chip: "bg-sunken text-ink-muted" },
} as const;

function refHref(r: Recommendation["references"][number]): string {
  if (r.kind === "assignment") return `/assignments?id=${r.id}`;
  if (r.kind === "session") return "/timetable";
  return r.subject_id ? `/learning?subject=${r.subject_id}` : "/learning";
}

function Recommendations({ recs }: { recs: Recommendation[] }) {
  if (recs.length === 0) return <div className="oc-panel"><Empty title="Nothing needs your attention right now">No deadlines in the next three days, no new material and no classes in the next two days.</Empty></div>;
  return (
    <ol className="oc-panel">
      {recs.map((r) => {
        const p = PRIORITY[r.priority];
        return (
          <li key={r.id} className="oc-reveal relative border-b border-line px-5 py-4 last:border-b-0 sm:px-6">
            <span className="absolute inset-y-4 left-0 w-1 rounded-r-full" style={{ background: p.bar }} aria-hidden="true" />
            <p className="flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold ${p.chip}`}>{p.label}</span>
              {r.subject_code && <span className="inline-flex items-center gap-1.5 font-mono text-xs text-ink-subtle"><SubjectMark tone={toneFor(r.subject_code)} className="size-2.5" />{r.subject_code}</span>}
            </p>
            <p className="mt-1.5 font-display text-lg leading-snug font-medium">{r.title}</p>
            <p className="text-sm text-ink-muted">{r.explanation}</p>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {r.references.map((ref) => (
                <li key={ref.kind + ref.id}><Link to={refHref(ref)} className="inline-block rounded-full bg-sunken px-2.5 py-1 text-xs font-medium hover:bg-accent-soft hover:text-accent">{ref.title}</Link></li>
              ))}
            </ul>
          </li>
        );
      })}
    </ol>
  );
}

function Plan({ available }: { available: boolean }) {
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!available) return null;
  return (
    <div className="space-y-3">
      <button type="button" disabled={busy} onClick={async () => {
        setBusy(true); setError(null);
        try { setText((await aiApi.studyPlan()).text); } catch (e) { setError(e instanceof ApiError ? e.message : "Could not write the plan"); } finally { setBusy(false); }
      }} className="inline-flex items-center gap-2 rounded-xl bg-accent-soft px-4 py-2.5 text-sm font-medium text-accent hover:bg-accent hover:text-white disabled:opacity-60">
        {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Sparkles className="size-4" aria-hidden="true" />} Turn this into a plan
      </button>
      <FormError message={error} />
      {text && (
        <div className="oc-reveal rounded-2xl bg-surface px-5 py-4 shadow-e1 ring-1 ring-line">
          <p className="oc-eyebrow mb-2">Written by the assistant from the recommendations above only</p>
          <Prose text={text} />
        </div>
      )}
    </div>
  );
}

function Figures({ c }: { c: StudyOverview["counts"] }) {
  const items = [
    { label: "To do", value: c.upcoming },
    { label: "Overdue", value: c.overdue, warn: c.overdue > 0 },
    { label: "Awaiting grade", value: c.submitted },
    { label: "Graded", value: c.graded },
    { label: "Resources", value: c.resources },
    { label: "Classes · 7 days", value: c.sessions_next_7_days },
  ];
  return (
    <dl className="oc-panel grid grid-cols-3 sm:grid-cols-6">
      {items.map((f) => (
        <div key={f.label} className="border-b border-line px-4 py-3 sm:border-b-0 sm:border-r last:border-r-0">
          <dt className="oc-eyebrow">{f.label}</dt>
          <dd className={`mt-1 font-display text-2xl leading-none font-medium ${f.warn ? "text-danger" : ""}`}>{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Study plan: real deadlines, materials and classes, with transparent, rule-based suggestions. */
export function StudyPage({ institution }: { institution: ActiveInstitution }) {
  const data = useApi((signal) => (institution.role === "student" ? aiApi.studyOverview(signal) : Promise.reject(new Error("students"))), [institution.role]);
  const status = useApi((signal) => aiApi.status(signal), []);
  const available = status.status === "ready" && status.data.available;

  if (institution.role !== "student") return <div className="oc-panel"><Empty title="The study plan is for students">It is built from a student's own enrolments, assignments and classes.</Empty></div>;

  return (
    <div className="space-y-8">
      <header className="flex items-start gap-4">
        <Compass className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
        <div>
          <p className="oc-eyebrow">Built from your OpenCampus records</p>
          <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Study plan</h1>
        </div>
      </header>
      {data.status === "loading" && <div className="oc-panel"><Loading label="Looking at your deadlines and materials…" /></div>}
      {data.status === "error" && <div className="oc-panel"><LoadError error={data.error} onRetry={data.reload} /></div>}
      {data.status === "ready" && (
        <>
          <Figures c={data.data.counts} />
          <div className="grid gap-8 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <section aria-labelledby="st-recs" className="space-y-4">
              <SectionHeading id="st-recs" title="Suggested next steps" accent="var(--oc-accent)" meta={`${data.data.recommendations.length}`} />
              <Recommendations recs={data.data.recommendations} />
              <Plan available={available} />
            </section>
            <div className="space-y-8">
              <section aria-labelledby="st-tasks">
                <SectionHeading id="st-tasks" title="Coming up" accent="var(--oc-subject-rose)" />
                <ul className="oc-panel">
                  {data.data.tasks.filter((t) => t.state === "upcoming" || t.state === "overdue_open").length === 0 && <li className="px-5 py-4 text-sm text-ink-subtle">Nothing to submit right now.</li>}
                  {data.data.tasks.filter((t) => t.state === "upcoming" || t.state === "overdue_open").map((t) => (
                    <li key={t.id} className="border-b border-line last:border-b-0">
                      <Link to={`/assignments?id=${t.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-sunken/60">
                        <SubjectMark tone={toneFor(t.subject_code)} className="size-2.5" />
                        <span className="min-w-0 flex-1 truncate text-sm font-medium">{t.title}</span>
                        <span className={`shrink-0 text-xs font-semibold ${t.state === "overdue_open" ? "text-danger" : "text-ink-muted"}`}>{relativeDeadline(t.due_at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
              <section aria-labelledby="st-classes">
                <SectionHeading id="st-classes" title="Classes" accent="var(--oc-subject-teal)" meta="next 7 days" />
                <ul className="oc-panel">
                  {data.data.sessions.length === 0 && <li className="px-5 py-4 text-sm text-ink-subtle">No classes scheduled.</li>}
                  {data.data.sessions.slice(0, 6).map((s) => (
                    <li key={s.id} className="flex items-center gap-3 border-b border-line px-5 py-3 text-sm last:border-b-0">
                      <CalendarDays className="size-4 text-ink-subtle" aria-hidden="true" />
                      <span className="flex-1"><span className="font-mono text-xs">{s.subject_code}</span> {s.subject_name}</span>
                      <span className="text-xs text-ink-muted">{formatDateTime(s.start_at)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          </div>
          <section aria-labelledby="st-subjects">
            <SectionHeading id="st-subjects" title="By subject" accent="var(--oc-subject-violet)" />
            {data.data.subjects.length === 0 ? (
              <div className="oc-panel"><Empty title="No enrolled subjects">Once you are enrolled, each subject's work and materials appear here.</Empty></div>
            ) : (
              <ul className="oc-panel">
                {data.data.subjects.map((s) => {
                  const share = s.assignments ? s.submitted / s.assignments : 0;
                  return (
                    <li key={s.subject_id} className="grid gap-2 border-b border-line px-5 py-4 last:border-b-0 sm:grid-cols-[minmax(0,1fr)_14rem] sm:items-center sm:px-6">
                      <div className="min-w-0">
                        <Link to={`/learning?subject=${s.subject_id}`} className="flex items-center gap-2 font-medium hover:text-accent"><SubjectMark tone={toneFor(s.code)} className="size-3" />{s.name}</Link>
                        <p className="font-mono text-[0.6875rem] text-ink-subtle">
                          {s.code} · {s.resources} resources{s.new_resources ? ` (${s.new_resources} new)` : ""}{s.next_session_at ? ` · next class ${formatDateTime(s.next_session_at)}` : ""}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-ink-muted">{s.assignments ? <><span className="font-semibold text-ink">{s.submitted}</span> of {s.assignments} assignments submitted</> : "No assignments yet"}</p>
                        {s.assignments > 0 && (
                          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-sunken" role="img" aria-label={`${s.submitted} of ${s.assignments} submitted`}>
                            <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${Math.max(share * 100, 2)}%`, background: `var(--oc-subject-${toneFor(s.code)})` }} />
                          </div>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            <p className="mt-2 font-mono text-[0.6875rem] text-ink-subtle">Progress counts submissions only. OpenCampus does not estimate grades or ability. Updated {formatDateTime(data.data.generated_at)}.</p>
          </section>
        </>
      )}
    </div>
  );
}
