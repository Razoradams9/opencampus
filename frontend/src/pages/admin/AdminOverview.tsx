import { ArrowUpRight, Building2, Clock, Megaphone } from "lucide-react";
import { LoadError, Loading } from "../../components/ui/DataState";
import { SectionHeading } from "../../components/ui/SectionHeading";
import { adminApi, type Overview } from "../../lib/admin/api";
import { formatDateTime, relativeDeadline } from "../../lib/academic/deadlines";
import { Link } from "../../lib/router";
import { useApi } from "../../lib/useApi";
import { ADMIN_SECTIONS } from "./AdminLayout";

/** Composition of the active membership as one proportional bar. */
function PeopleBar({ people }: { people: Overview["people"] }) {
  const parts = [
    { label: "Students", value: people.students, color: "var(--oc-subject-cobalt)" },
    { label: "Faculty", value: people.faculty, color: "var(--oc-subject-teal)" },
    { label: "Admins", value: people.admins, color: "var(--oc-subject-violet)" },
  ];
  const total = parts.reduce((n, p) => n + p.value, 0);
  return (
    <div>
      <p className="font-display text-5xl leading-none font-medium">{total}</p>
      <p className="mt-1 text-sm text-ink-muted">active members{people.suspended ? ` · ${people.suspended} suspended` : ""}</p>
      <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-sunken" role="img" aria-label={parts.map((p) => `${p.value} ${p.label.toLowerCase()}`).join(", ")}>
        {parts.map((p) => p.value > 0 && <span key={p.label} style={{ width: `${(p.value / total) * 100}%`, background: p.color }} className="transition-[width] duration-500" />)}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-2">
            <span className="size-2.5 rounded-full" style={{ background: p.color }} aria-hidden="true" />
            <span className="font-semibold">{p.value}</span> <span className="text-ink-muted">{p.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A ruled row of figures: one panel, not a grid of identical cards. */
function Figures({ items }: { items: { label: string; value: number; hint?: string }[] }) {
  return (
    <dl className="grid grid-cols-2 divide-line sm:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))] sm:divide-x">
      {items.map((f) => (
        <div key={f.label} className="border-b border-line px-5 py-4 sm:border-b-0">
          <dt className="oc-eyebrow">{f.label}</dt>
          <dd className="mt-1 font-display text-3xl leading-none font-medium">{f.value}</dd>
          {f.hint && <dd className="mt-1 text-xs text-ink-subtle">{f.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

const PRIORITY_DOT = { urgent: "var(--oc-danger)", important: "var(--oc-subject-amber)", normal: "var(--oc-line-strong)" } as const;

export function AdminOverview() {
  const data = useApi((signal) => adminApi.overview(signal), []);
  if (data.status === "loading") return <div className="oc-panel"><Loading label="Calculating your institution's figures…" /></div>;
  if (data.status === "error") return <div className="oc-panel"><LoadError error={data.error} onRetry={data.reload} /></div>;
  const o = data.data;
  const inst = o.institution;

  return (
    <div className="space-y-10">
      <section aria-label="Institution" className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="oc-panel px-6 py-6">
          <p className="flex items-center gap-2 font-mono text-xs text-ink-subtle">
            <Building2 className="size-3.5" aria-hidden="true" /> {inst.slug} · {inst.timezone} ·{" "}
            <span className={inst.status === "active" ? "text-success" : "text-danger"}>{inst.status}</span>
          </p>
          <p className="mt-3 max-w-prose text-[0.9375rem] leading-relaxed text-ink-muted">
            {inst.description ?? <>No description yet. <Link to="/admin/settings" className="font-medium text-accent hover:underline">Add one in Settings</Link>.</>}
          </p>
          <p className="mt-4 text-sm">
            <span className="text-ink-subtle">Current period: </span>
            <span className="font-semibold">{inst.current_academic_year ? `${inst.current_academic_year} · ${inst.current_academic_period ?? "—"}` : "not set"}</span>
          </p>
        </div>
        <div className="oc-panel px-6 py-6"><PeopleBar people={o.people} /></div>
      </section>

      <section aria-labelledby="ov-academics">
        <SectionHeading id="ov-academics" title="Academics" accent="var(--oc-subject-cobalt)" />
        <div className="oc-panel">
          <Figures items={[
            { label: "Active courses", value: o.academics.active_courses },
            { label: "Subjects", value: o.academics.active_subjects },
            { label: "Active enrolments", value: o.academics.active_enrolments },
            { label: "Teaching assignments", value: o.academics.active_faculty_assignments },
            { label: "Classes this week", value: o.academics.sessions_this_week },
          ]} />
        </div>
      </section>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section aria-labelledby="ov-deadlines">
          <SectionHeading id="ov-deadlines" title="Upcoming deadlines" accent="var(--oc-subject-rose)" meta={`next ${o.coursework.upcoming_assignments} in 14 days`} />
          <div className="oc-panel">
            <p className="flex flex-wrap gap-x-6 gap-y-1 border-b border-line bg-sunken/50 px-5 py-2.5 text-sm">
              <span><span className="font-semibold">{o.coursework.pending_submissions}</span> <span className="text-ink-muted">waiting to be graded</span></span>
              <span><span className="font-semibold">{o.coursework.submissions_last_7_days}</span> <span className="text-ink-muted">{o.coursework.submissions_last_7_days === 1 ? "submission" : "submissions"} this week</span></span>
            </p>
            {o.upcoming_deadlines.length === 0 ? (
              <p className="px-5 py-6 text-sm text-ink-subtle">No published assignments are due in the next two weeks.</p>
            ) : (
              <ul>
                {o.upcoming_deadlines.map((d) => {
                  const share = d.enrolled_students ? d.submitted_students / d.enrolled_students : 0;
                  return (
                    <li key={d.id} className="grid gap-2 border-b border-line px-5 py-3.5 last:border-b-0 sm:grid-cols-[minmax(0,1fr)_11rem] sm:items-center">
                      <div className="min-w-0">
                        <p className="truncate font-medium">{d.title}</p>
                        <p className="font-mono text-[0.6875rem] text-ink-subtle">{d.subject_code} · {d.course_code} · <Clock className="inline size-3" aria-hidden="true" /> {relativeDeadline(d.due_at)}</p>
                      </div>
                      <div>
                        <p className="text-xs text-ink-muted"><span className="font-semibold text-ink">{d.submitted_students}</span> of {d.enrolled_students} submitted</p>
                        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-sunken" role="img" aria-label={`${Math.round(share * 100)}% submitted`}>
                          <div className="h-full rounded-full bg-subject-teal" style={{ width: `${Math.max(share * 100, 2)}%` }} />
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </section>

        <section aria-labelledby="ov-news">
          <SectionHeading id="ov-news" title="Recent announcements" accent="var(--oc-subject-amber)" />
          <div className="oc-panel">
            {o.recent_announcements.length === 0 ? (
              <p className="px-5 py-6 text-sm text-ink-subtle">Nothing published yet.</p>
            ) : (
              <ul>
                {o.recent_announcements.map((a) => (
                  <li key={a.id} className="flex gap-3 border-b border-line px-5 py-3.5 last:border-b-0">
                    <span className="mt-1.5 size-2 shrink-0 rounded-full" style={{ background: PRIORITY_DOT[a.priority] }} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="font-medium">{a.title}</p>
                      <p className="font-mono text-[0.6875rem] text-ink-subtle">{a.target_code ?? "Institution-wide"} · {formatDateTime(a.published_at)} · <span className="capitalize">{a.priority}</span></p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <Link to="/announcements" className="flex items-center gap-1.5 border-t border-line px-5 py-2.5 text-sm font-medium text-accent hover:bg-sunken/60">
              <Megaphone className="size-4" aria-hidden="true" /> Announcements
            </Link>
          </div>
        </section>
      </div>

      <nav aria-label="Administration shortcuts">
        <p className="oc-eyebrow mb-2">Go to</p>
        <ul className="flex flex-wrap gap-2">
          {ADMIN_SECTIONS.filter((s) => s.to !== "/admin").map((s) => (
            <li key={s.to}>
              <Link to={s.to} className="inline-flex items-center gap-1.5 rounded-full bg-surface px-4 py-2 text-sm font-medium shadow-e1 ring-1 ring-line transition-colors hover:text-accent hover:ring-accent/30">
                {s.label} <ArrowUpRight className="size-3.5" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <p className="font-mono text-[0.6875rem] text-ink-subtle">Figures calculated {formatDateTime(o.generated_at)} from live records.</p>
    </div>
  );
}
