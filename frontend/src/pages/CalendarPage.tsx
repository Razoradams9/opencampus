import { CalendarDays, ChevronLeft, ChevronRight, Download, Link2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ConfirmButton } from "../components/ui/ConfirmButton";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { Button, Select } from "../components/ui/Form";
import { SectionHeading } from "../components/ui/SectionHeading";
import { ApiError } from "../lib/api";
import { loadMySubjects } from "../lib/academic/mySubjects";
import { addDaysKey, dateKey, formatClock, formatDayKey } from "../lib/academic/format";
import type { ActiveInstitution } from "../lib/auth/types";
import { calendarApi, KIND_META, type CalendarEvent, type CalendarQuery, type EventKind, type FeedCreated } from "../lib/calendar/api";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";
import { useMediaQuery } from "../lib/useMediaQuery";

type View = "month" | "week" | "agenda";
const ALL_KINDS: EventKind[] = ["class", "deadline", "announcement"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const browserToday = () => dateKey(new Date().toISOString(), Intl.DateTimeFormat().resolvedOptions().timeZone);
const mondayOf = (key: string) => {
  const [y, m, d] = key.split("-").map(Number);
  const dow = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return addDaysKey(key, -dow);
};
const firstOfMonth = (key: string) => key.slice(0, 8) + "01";
const shiftMonth = (key: string, n: number) => {
  const [y, m] = key.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + n, 1));
  return d.toISOString().slice(0, 10);
};

function rangeFor(view: View, anchor: string): { start: string; end: string; title: string } {
  if (view === "week") {
    const start = mondayOf(anchor);
    const end = addDaysKey(start, 7);
    return { start, end, title: `${formatDayKey(start, { day: "numeric", month: "short" })} – ${formatDayKey(addDaysKey(end, -1), { day: "numeric", month: "short", year: "numeric" })}` };
  }
  if (view === "agenda") {
    return { start: anchor, end: addDaysKey(anchor, 30), title: `From ${formatDayKey(anchor, { day: "numeric", month: "long" })}` };
  }
  const first = firstOfMonth(anchor);
  const start = mondayOf(first);
  return { start, end: addDaysKey(start, 42), title: formatDayKey(first, { month: "long", year: "numeric" }) };
}

const dayOf = (e: CalendarEvent, tz: string) => (e.all_day ? e.local_date : dateKey(e.starts_at, tz));

function timeLabel(e: CalendarEvent, tz: string): string {
  if (e.all_day) return "All day";
  if (e.kind === "deadline") return `Due ${formatClock(e.starts_at, tz)}`;
  return `${formatClock(e.starts_at, tz)}–${formatClock(e.ends_at, tz)}`;
}

function KindDot({ kind }: { kind: EventKind }) {
  const shape = kind === "deadline" ? "rotate-45 rounded-[2px]" : kind === "announcement" ? "rounded-[2px]" : "rounded-full";
  return <span className={`inline-block size-2 shrink-0 ${shape}`} style={{ background: KIND_META[kind].color }} aria-hidden="true" />;
}

function Chip({ e, tz, onOpen, compact }: { e: CalendarEvent; tz: string; onOpen: (e: CalendarEvent) => void; compact?: boolean }) {
  const cancelled = e.status === "cancelled";
  return (
    <button
      type="button"
      onClick={() => onOpen(e)}
      className={`flex w-full min-w-0 items-center gap-1.5 rounded-md px-1.5 py-0.5 text-left text-[0.75rem] hover:bg-sunken ${cancelled ? "text-ink-subtle line-through" : "text-ink"}`}
      title={`${KIND_META[e.kind].label}: ${e.title}`}
    >
      <KindDot kind={e.kind} />
      {!compact && !e.all_day && <span className="shrink-0 font-mono text-[0.6875rem] text-ink-subtle">{formatClock(e.starts_at, tz)}</span>}
      <span className="truncate">{e.subject && e.kind === "class" ? e.subject.code : e.title}</span>
      <span className="sr-only">{KIND_META[e.kind].label}{cancelled ? ", cancelled" : ""}</span>
    </button>
  );
}

function MonthGrid({ start, month, events, tz, today, onOpen }: { start: string; month: string; events: Map<string, CalendarEvent[]>; tz: string; today: string; onOpen: (e: CalendarEvent) => void }) {
  const days = Array.from({ length: 42 }, (_, i) => addDaysKey(start, i));
  return (
    <div role="grid" aria-label="Month" className="overflow-hidden rounded-2xl bg-surface shadow-e1 ring-1 ring-line">
      <div role="row" className="grid grid-cols-7 border-b border-line">
        {WEEKDAYS.map((d) => (
          <div key={d} role="columnheader" className="px-2 py-2 font-mono text-[0.6875rem] tracking-wide text-ink-subtle uppercase">{d}</div>
        ))}
      </div>
      <div className="grid grid-cols-7">
        {days.map((d) => {
          const list = events.get(d) ?? [];
          const inMonth = d.slice(0, 7) === month.slice(0, 7);
          return (
            <div key={d} role="gridcell" aria-label={formatDayKey(d, { weekday: "long", day: "numeric", month: "long" })} className={`min-h-28 border-r border-b border-line p-1.5 [&:nth-child(7n)]:border-r-0 ${inMonth ? "" : "bg-canvas/50"}`}>
              <p className={`mb-1 px-1 font-mono text-xs ${d === today ? "inline-grid size-6 place-items-center rounded-full bg-accent px-0 text-white" : inMonth ? "text-ink-muted" : "text-ink-subtle/60"}`}>{Number(d.slice(8))}</p>
              <div className="space-y-0.5">
                {list.slice(0, 3).map((e) => <Chip key={e.uid} e={e} tz={tz} onOpen={onOpen} compact />)}
                {list.length > 3 && <p className="px-1.5 text-[0.6875rem] text-ink-subtle">+{list.length - 3} more</p>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function WeekColumns({ start, events, tz, today, onOpen }: { start: string; events: Map<string, CalendarEvent[]>; tz: string; today: string; onOpen: (e: CalendarEvent) => void }) {
  const days = Array.from({ length: 7 }, (_, i) => addDaysKey(start, i));
  return (
    <div className="grid overflow-hidden rounded-2xl bg-surface shadow-e1 ring-1 ring-line md:grid-cols-7">
      {days.map((d) => (
        <section key={d} aria-label={formatDayKey(d, { weekday: "long", day: "numeric", month: "long" })} className="min-h-40 border-b border-line p-2 md:border-r md:border-b-0 md:last:border-r-0">
          <p className={`mb-2 px-1 ${d === today ? "text-accent" : "text-ink-muted"}`}>
            <span className="font-mono text-[0.6875rem] tracking-wide uppercase">{formatDayKey(d, { weekday: "short" })}</span>{" "}
            <span className="font-display text-xl">{Number(d.slice(8))}</span>
          </p>
          <div className="space-y-1">
            {(events.get(d) ?? []).map((e) => <Chip key={e.uid} e={e} tz={tz} onOpen={onOpen} />)}
          </div>
        </section>
      ))}
    </div>
  );
}

function Agenda({ events, tz, today, onOpen }: { events: Map<string, CalendarEvent[]>; tz: string; today: string; onOpen: (e: CalendarEvent) => void }) {
  const days = [...events.keys()].sort();
  if (days.length === 0) return <div className="rounded-2xl bg-surface shadow-e1 ring-1 ring-line"><Empty title="Nothing scheduled">No classes, deadlines or highlighted notices in this period.</Empty></div>;
  return (
    <ol className="space-y-6">
      {days.map((d) => (
        <li key={d}>
          <h3 className={`mb-2 flex items-baseline gap-3 border-b border-line pb-1 ${d === today ? "text-accent" : ""}`}>
            <span className="font-display text-2xl leading-none">{formatDayKey(d, { day: "numeric" })}</span>
            <span className="font-mono text-xs tracking-wide text-ink-subtle uppercase">{formatDayKey(d, { weekday: "long", month: "short" })}{d === today ? " · Today" : ""}</span>
          </h3>
          <ul className="space-y-1">
            {(events.get(d) ?? []).map((e) => (
              <li key={e.uid}>
                <button type="button" onClick={() => onOpen(e)} className="grid w-full grid-cols-[5.5rem_1fr] items-baseline gap-3 rounded-lg px-2 py-2 text-left hover:bg-sunken/60 sm:grid-cols-[7rem_1fr]">
                  <span className="font-mono text-xs text-ink-subtle">{timeLabel(e, tz)}</span>
                  <span className="min-w-0">
                    <span className={`flex items-center gap-2 ${e.status === "cancelled" ? "text-ink-subtle line-through" : "font-medium"}`}>
                      <KindDot kind={e.kind} /> <span className="truncate">{e.title}</span>
                    </span>
                    <span className="block truncate text-xs text-ink-subtle">
                      {KIND_META[e.kind].label}{e.status === "cancelled" ? " · Cancelled" : ""}{e.location ? ` · ${e.location}` : ""}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

function Details({ e, tz, onClose }: { e: CalendarEvent; tz: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <aside role="dialog" aria-modal="false" aria-labelledby="ev-title" className="oc-reveal fixed inset-x-3 bottom-24 z-30 rounded-2xl bg-surface p-5 shadow-e3 ring-1 ring-line sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96 lg:bottom-6">
      <div className="flex items-start justify-between gap-3">
        <p className="flex items-center gap-2 font-mono text-[0.6875rem] tracking-wide text-ink-subtle uppercase">
          <KindDot kind={e.kind} /> {KIND_META[e.kind].label}{e.status === "cancelled" && <span className="rounded bg-danger-soft px-1.5 text-danger">Cancelled</span>}
        </p>
        <button type="button" onClick={onClose} aria-label="Close details" className="rounded-oc p-1 text-ink-subtle hover:bg-sunken"><X className="size-4" aria-hidden="true" /></button>
      </div>
      <h3 id="ev-title" className={`mt-2 font-display text-xl leading-snug ${e.status === "cancelled" ? "line-through" : ""}`}>{e.title}</h3>
      <dl className="mt-3 space-y-1.5 text-sm">
        <div className="flex gap-2"><dt className="w-16 shrink-0 text-ink-subtle">When</dt><dd>{formatDayKey(dayOf(e, tz), { weekday: "short", day: "numeric", month: "short" })} · {timeLabel(e, tz)}</dd></div>
        {e.location && <div className="flex gap-2"><dt className="w-16 shrink-0 text-ink-subtle">Where</dt><dd>{e.location}</dd></div>}
        {e.subject && <div className="flex gap-2"><dt className="w-16 shrink-0 text-ink-subtle">Subject</dt><dd>{e.subject.code} · {e.subject.name}</dd></div>}
        {e.detail && <div className="flex gap-2"><dt className="w-16 shrink-0 text-ink-subtle">Note</dt><dd>{e.detail}</dd></div>}
      </dl>
      <p className="mt-2 font-mono text-[0.6875rem] text-ink-subtle">Times in {tz}</p>
      {e.link && <Link to={e.link} className="mt-4 inline-block text-sm font-semibold text-accent hover:underline">Open in OpenCampus →</Link>}
    </aside>
  );
}

function Subscription() {
  const feed = useApi((s) => calendarApi.feed(s), []);
  const [created, setCreated] = useState<FeedCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const url = created ? `${window.location.origin}${created.path}` : null;
  const rotate = async () => {
    setError(null);
    try {
      setCreated(await calendarApi.rotateFeed());
      feed.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create the link");
    }
  };
  const revoke = async () => {
    await calendarApi.revokeFeed();
    setCreated(null);
    feed.reload();
  };
  const active = feed.data?.active;
  return (
    <section aria-labelledby="sub-h" className="rounded-2xl bg-surface p-5 shadow-e1 ring-1 ring-line sm:p-6">
      <h2 id="sub-h" className="flex items-center gap-2 font-display text-xl"><Link2 className="size-4 text-accent" aria-hidden="true" /> Subscribe from another calendar app</h2>
      <p className="mt-1 max-w-prose text-sm text-ink-muted">
        A private, read-only link your calendar app checks for updates (roughly hourly, depending on the app). It shows only what you can see here, from 30 days ago to 6 months ahead.
      </p>
      <p className="mt-2 max-w-prose text-xs text-ink-subtle">
        Anyone who has the link can read your schedule without signing in, so treat it like a password. Rotating it breaks the old link; revoking turns it off. One-way only: changes made in the other app are not sent back.
      </p>
      {url && (
        <div className="mt-4 rounded-xl bg-canvas p-3 ring-1 ring-line">
          <p className="text-xs font-semibold">Copy this link now. It won't be shown again.</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded bg-surface px-2 py-1.5 font-mono text-xs ring-1 ring-line" title={url}>{url}</code>
            <Button onClick={() => navigator.clipboard?.writeText(url).then(() => setCopied(true))}>{copied ? "Copied" : "Copy"}</Button>
          </div>
        </div>
      )}
      {feed.status === "error" && <LoadError error={feed.error} onRetry={feed.reload} />}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {active && !url && <span className="font-mono text-xs text-ink-subtle">Active link ending …{feed.data?.hint}{feed.data?.last_used_at ? ` · last fetched ${new Date(feed.data.last_used_at).toLocaleString()}` : " · not fetched yet"}</span>}
        {active ? (
          <>
            <ConfirmButton label="Rotate link" confirmLabel="Rotate" question="The current link will stop working." variant="secondary" onConfirm={rotate} />
            <ConfirmButton label="Revoke" confirmLabel="Revoke" question="Turn off the subscription link?" onConfirm={revoke} />
          </>
        ) : feed.status === "ready" ? (
          <Button variant="primary" onClick={() => void rotate()}>Create private link</Button>
        ) : null}
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
    </section>
  );
}

export function CalendarPage({ institution }: { institution: ActiveInstitution }) {
  const narrow = useMediaQuery("(max-width: 767px)");
  const [view, setView] = useState<View>(() => (window.matchMedia?.("(max-width: 767px)").matches ? "agenda" : "month"));
  const [anchor, setAnchor] = useState(browserToday);
  const [kinds, setKinds] = useState<EventKind[]>(ALL_KINDS);
  const [subjectId, setSubjectId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [open, setOpen] = useState<CalendarEvent | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const admin = institution.role === "college_admin";
  const effectiveView: View = narrow && view === "month" ? "agenda" : view;
  const range = rangeFor(effectiveView, anchor);

  const subjects = useApi((s) => loadMySubjects(institution.role, s), [institution.role]);
  const courses = useMemo(() => [...new Map((subjects.data ?? []).map((x) => [x.course.id, x.course])).values()], [subjects.data]);
  const query: CalendarQuery = { start: range.start, end: range.end, kinds, subjectId: subjectId || undefined, courseId: courseId || undefined, institution: admin };
  const data = useApi((s) => calendarApi.events(query, s), [range.start, range.end, kinds.join(), subjectId, courseId, admin]);
  const tz = data.data?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const today = dateKey(new Date().toISOString(), tz);

  const byDay = useMemo(() => {
    const m = new Map<string, CalendarEvent[]>();
    for (const e of data.data?.events ?? []) {
      const d = dayOf(e, tz);
      m.set(d, [...(m.get(d) ?? []), e]);
    }
    return m;
  }, [data.data, tz]);

  const step = (n: number) => setAnchor((a) => (effectiveView === "month" ? shiftMonth(firstOfMonth(a), n) : addDaysKey(a, n * (effectiveView === "week" ? 7 : 30))));
  const toggleKind = (k: EventKind) => setKinds((ks) => (ks.includes(k) ? (ks.length > 1 ? ks.filter((x) => x !== k) : ks) : [...ks, k]));

  const download = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const body = await calendarApi.exportIcs(query);
      const href = URL.createObjectURL(new Blob([body], { type: "text/calendar" }));
      const a = Object.assign(document.createElement("a"), { href, download: `opencampus-${range.start}.ics` });
      a.click();
      URL.revokeObjectURL(href);
    } catch (e) {
      setExportError(e instanceof ApiError ? e.message : "Export failed");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-start gap-4">
          <CalendarDays className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
          <div>
            <p className="oc-eyebrow">{institution.name}{admin ? " · Institution-wide" : ""}</p>
            <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Calendar</h1>
          </div>
        </div>
        <div role="tablist" aria-label="View" className="flex rounded-xl bg-surface p-1 shadow-e1">
          {(["month", "week", "agenda"] as const).filter((v) => !(narrow && v === "month")).map((v) => (
            <button key={v} role="tab" aria-selected={effectiveView === v} type="button" onClick={() => setView(v)} className={`rounded-lg px-3.5 py-1.5 text-sm font-medium capitalize transition-colors ${effectiveView === v ? "bg-accent-soft text-accent" : "text-ink-muted hover:text-ink"}`}>
              {v}
            </button>
          ))}
        </div>
      </header>

      <div className="flex flex-wrap items-end gap-3">
        <fieldset className="flex flex-wrap gap-1.5">
          <legend className="sr-only">Event types</legend>
          {ALL_KINDS.map((k) => (
            <label key={k} className={`flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1.5 text-sm ring-1 transition-colors ${kinds.includes(k) ? "bg-surface ring-line-strong" : "text-ink-subtle ring-line"}`}>
              <input type="checkbox" className="sr-only" checked={kinds.includes(k)} onChange={() => toggleKind(k)} />
              <KindDot kind={k} /> {KIND_META[k].plural}
            </label>
          ))}
        </fieldset>
        <div className="w-44"><Select id="cal-course" label="Course" value={courseId} onChange={(e) => { setCourseId(e.target.value); setSubjectId(""); }}>
          <option value="">All courses</option>
          {courses.map((c) => <option key={c.id} value={c.id}>{c.code}</option>)}
        </Select></div>
        <div className="w-52"><Select id="cal-subject" label="Subject" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
          <option value="">All subjects</option>
          {(subjects.data ?? []).filter((x) => !courseId || x.course.id === courseId).map((x) => <option key={x.subject.id} value={x.subject.id}>{x.subject.code} · {x.subject.name}</option>)}
        </Select></div>
        <Button className="ml-auto" icon={<Download className="size-4" aria-hidden="true" />} busy={exporting} onClick={() => void download()}>Export .ics</Button>
      </div>
      {exportError && <p role="alert" className="text-sm text-danger">{exportError}</p>}

      <section aria-labelledby="cal-range">
        <SectionHeading
          id="cal-range"
          title={range.title}
          accent="var(--oc-accent)"
          meta={
            <span className="flex items-center gap-1 font-sans">
              <button type="button" onClick={() => step(-1)} aria-label="Previous" className="rounded-oc p-1.5 hover:bg-sunken"><ChevronLeft className="size-4" aria-hidden="true" /></button>
              <button type="button" onClick={() => setAnchor(today)} className="rounded-oc px-2 py-1 text-sm font-medium hover:bg-sunken">Today</button>
              <button type="button" onClick={() => step(1)} aria-label="Next" className="rounded-oc p-1.5 hover:bg-sunken"><ChevronRight className="size-4" aria-hidden="true" /></button>
            </span>
          }
        />
        {data.status === "loading" ? (
          <div className="rounded-2xl bg-surface shadow-e1 ring-1 ring-line"><Loading label="Loading calendar…" /></div>
        ) : data.status === "error" ? (
          <div className="rounded-2xl bg-surface shadow-e1 ring-1 ring-line"><LoadError error={data.error} onRetry={data.reload} /></div>
        ) : effectiveView === "month" ? (
          <MonthGrid start={range.start} month={firstOfMonth(anchor)} events={byDay} tz={tz} today={today} onOpen={setOpen} />
        ) : effectiveView === "week" ? (
          <WeekColumns start={range.start} events={byDay} tz={tz} today={today} onOpen={setOpen} />
        ) : (
          <Agenda events={byDay} tz={tz} today={today} onOpen={setOpen} />
        )}
        <p className="mt-2 font-mono text-[0.6875rem] text-ink-subtle">Times shown in {tz}. Notices are important or urgent announcements, on the day they were published.</p>
      </section>

      <Subscription />
      {open && <Details e={open} tz={tz} onClose={() => setOpen(null)} />}
    </div>
  );
}
