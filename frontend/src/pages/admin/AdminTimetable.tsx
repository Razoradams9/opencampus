import { ChevronLeft, ChevronRight, Pencil, Plus, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { Empty, LoadError, Loading } from "../../components/ui/DataState";
import { Button, Select, TextInput } from "../../components/ui/Form";
import { SectionHeading } from "../../components/ui/SectionHeading";
import { SubjectMark } from "../../components/ui/SubjectMark";
import { ApiError } from "../../lib/api";
import { academicAdmin, utcToZoned, zonedToUtc } from "../../lib/admin/academic";
import { addDaysKey, dateKey, formatClock, formatDayKey, toneFor } from "../../lib/academic/format";
import type { ClassSession, FacultyAssignment } from "../../lib/academic/types";
import { useApi } from "../../lib/useApi";

interface Conflict {
  code: string;
  message: string;
  start: string;
  end: string;
  roomId: string | null;
  facultyId: string | null;
}

function overlaps(s: ClassSession, c: Conflict): boolean {
  if (s.status !== "scheduled" || !(s.start_at < c.end && s.end_at > c.start)) return false;
  return c.code === "room_conflict" ? s.room?.id === c.roomId : s.faculty.membership_id === c.facultyId;
}

function SessionForm({ timeZone, assignments, rooms, editing, defaultDate, onDone, onConflict }: {
  timeZone: string;
  assignments: FacultyAssignment[];
  rooms: { id: string; name: string; building: string }[];
  editing: ClassSession | null;
  defaultDate: string;
  onDone: (changed: boolean) => void;
  onConflict: (c: Conflict) => void;
}) {
  const start = editing ? utcToZoned(editing.start_at, timeZone) : { date: defaultDate, time: "09:00" };
  const end = editing ? utcToZoned(editing.end_at, timeZone) : { date: defaultDate, time: "10:00" };
  const [f, setF] = useState({ assignment: editing?.faculty_assignment_id ?? "", room: editing?.room?.id ?? "", date: start.date, start: start.time, end: end.time });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = { faculty_assignment_id: f.assignment, room_id: f.room || null, start_at: zonedToUtc(f.date, f.start, timeZone), end_at: zonedToUtc(f.date, f.end, timeZone) };
    try {
      if (editing) await academicAdmin.updateSession(editing.id, body);
      else await academicAdmin.createSession(body);
      onDone(true);
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && (e.code === "room_conflict" || e.code === "faculty_conflict")) {
        const a = assignments.find((x) => x.id === f.assignment);
        onConflict({ code: e.code, message: e.message, start: body.start_at.replace(".000Z", "Z"), end: body.end_at.replace(".000Z", "Z"), roomId: body.room_id, facultyId: a?.faculty.membership_id ?? null });
      }
      setError(e instanceof ApiError ? e.message : "Could not save the session");
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal grid gap-4 border-b border-line bg-sunken/60 px-5 py-5 sm:grid-cols-2 sm:px-6 xl:grid-cols-[1.6fr_1fr_9rem_7rem_7rem]" aria-label={editing ? "Edit session" : "New session"}>
      <Select id="ses-assignment" label="Subject and teacher" required value={f.assignment} onChange={(e) => set("assignment", e.target.value)}>
        <option value="" disabled>Choose…</option>
        {assignments.map((a) => <option key={a.id} value={a.id}>{a.subject.code} {a.subject.name} · {a.faculty.full_name} · {a.academic_period}</option>)}
      </Select>
      <Select id="ses-room" label="Room" value={f.room} onChange={(e) => set("room", e.target.value)}>
        <option value="">To be confirmed</option>
        {rooms.map((r) => <option key={r.id} value={r.id}>{[r.name, r.building].filter(Boolean).join(", ")}</option>)}
      </Select>
      <TextInput id="ses-date" label="Date" type="date" required value={f.date} onChange={(e) => set("date", e.target.value)} />
      <TextInput id="ses-start" label="Starts" type="time" required value={f.start} onChange={(e) => set("start", e.target.value)} />
      <TextInput id="ses-end" label="Ends" type="time" required value={f.end} onChange={(e) => set("end", e.target.value)} />
      <div className="sm:col-span-2 xl:col-span-5">
        <p className="mb-2 text-xs text-ink-subtle">Times are in the institution's time zone ({timeZone}).</p>
        <FormError message={error} />
        <div className="mt-2 flex flex-wrap gap-2">
          <Button type="submit" variant="primary" busy={busy}>{editing ? "Save session" : "Schedule"}</Button>
          {editing && editing.status === "scheduled" && <Button variant="danger" onClick={async () => { if (window.confirm("Cancel this session? It stays on record as cancelled.")) { await academicAdmin.cancelSession(editing.id); onDone(true); } }}>Cancel session</Button>}
          <Button variant="ghost" onClick={() => onDone(false)}>Close</Button>
        </div>
      </div>
    </form>
  );
}

function Rooms() {
  const rooms = useApi((signal) => academicAdmin.rooms(signal), []);
  const [f, setF] = useState({ name: "", building: "", capacity: "" });
  const [error, setError] = useState<string | null>(null);
  return (
    <section aria-labelledby="rooms-title">
      <SectionHeading id="rooms-title" title="Rooms" accent="var(--oc-subject-amber)" />
      <div className="oc-panel">
        <form onSubmit={async (e) => {
          e.preventDefault();
          setError(null);
          try {
            await academicAdmin.createRoom({ name: f.name, building: f.building, capacity: f.capacity ? Number(f.capacity) : null });
            setF({ name: "", building: "", capacity: "" });
            rooms.reload();
          } catch (err) { setError(err instanceof ApiError ? err.message : "Could not add the room"); }
        }} className="grid gap-3 border-b border-line px-5 py-4 sm:grid-cols-[1fr_1fr_7rem_auto] sm:items-end sm:px-6">
          <TextInput id="room-name" label="Room" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <TextInput id="room-building" label="Building" value={f.building} onChange={(e) => setF({ ...f, building: e.target.value })} />
          <TextInput id="room-cap" label="Seats" type="number" min={1} value={f.capacity} onChange={(e) => setF({ ...f, capacity: e.target.value })} />
          <Button type="submit">Add room</Button>
          <div className="sm:col-span-4"><FormError message={error} /></div>
        </form>
        {rooms.status === "ready" && (
          <ul className="flex flex-wrap gap-2 px-5 py-4 sm:px-6">
            {rooms.data.length === 0 && <li className="text-sm text-ink-subtle">No rooms yet.</li>}
            {rooms.data.map((r) => <li key={r.id} className="rounded-full bg-sunken px-3 py-1 text-sm">{[r.name, r.building].filter(Boolean).join(", ")}{r.capacity ? <span className="text-ink-subtle"> · {r.capacity}</span> : null}</li>)}
          </ul>
        )}
      </div>
    </section>
  );
}

export function AdminTimetable() {
  const [weekOf, setWeekOf] = useState<string | null>(null);
  const [filters, setFilters] = useState({ course_id: "", faculty_membership_id: "", room_id: "" });
  const week = useApi((signal) => academicAdmin.week({ week: weekOf, ...filters }, signal), [weekOf, JSON.stringify(filters)]);
  const assignments = useApi((signal) => academicAdmin.assignments({ status: "active" }, signal), []);
  const rooms = useApi((signal) => academicAdmin.rooms(signal), []);
  const courses = useApi((signal) => academicAdmin.courses(signal), []);
  const [form, setForm] = useState<{ editing: ClassSession | null } | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [shownStart, setShownStart] = useState<string | null>(null);
  const [tz, setTz] = useState<string | null>(null);
  // Remember the last loaded week and zone so the form survives a refetch
  // (e.g. jumping to the week of a conflict) without losing what was typed.
  if (week.status === "ready" && week.data.week_start !== shownStart) setShownStart(week.data.week_start);
  if (week.status === "ready" && week.data.timezone !== tz) setTz(week.data.timezone);
  const days = useMemo(() => {
    if (week.status !== "ready") return [];
    const keys = Array.from({ length: 7 }, (_, i) => addDaysKey(week.data.week_start, i));
    return keys.map((k) => ({ key: k, sessions: week.data.sessions.filter((s) => dateKey(s.start_at, week.data.timezone) === k) })).filter((d) => d.sessions.length > 0);
  }, [week]);
  const faculty = useMemo(() => {
    const m = new Map<string, string>();
    if (assignments.status === "ready") for (const a of assignments.data) m.set(a.faculty.membership_id, a.faculty.full_name);
    return [...m];
  }, [assignments]);
  const control = "h-10 rounded-xl border border-line-strong bg-surface px-3 text-sm focus:border-accent focus:outline-none";

  return (
    <div className="space-y-10">
      <section aria-labelledby="tt-title">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <SectionHeading id="tt-title" title="Institution timetable" accent="var(--oc-subject-cobalt)" className="mb-0" />
          <nav aria-label="Week" className="flex items-center gap-1 rounded-xl bg-surface p-1 shadow-e1">
            <button type="button" aria-label="Previous week" disabled={!shownStart} onClick={() => shownStart && setWeekOf(addDaysKey(shownStart, -7))} className="grid size-9 place-items-center rounded-oc hover:bg-sunken"><ChevronLeft className="size-4" aria-hidden="true" /></button>
            <span className="min-w-[9.5rem] text-center font-mono text-xs" aria-live="polite">{shownStart ? `${formatDayKey(shownStart, { day: "numeric", month: "short" })} – ${formatDayKey(addDaysKey(shownStart, 6), { day: "numeric", month: "short" })}` : "…"}</span>
            <button type="button" aria-label="Next week" disabled={!shownStart} onClick={() => shownStart && setWeekOf(addDaysKey(shownStart, 7))} className="grid size-9 place-items-center rounded-oc hover:bg-sunken"><ChevronRight className="size-4" aria-hidden="true" /></button>
          </nav>
        </div>
        <div className="oc-panel">
          <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-4 sm:px-6">
            <select aria-label="Course" value={filters.course_id} onChange={(e) => setFilters({ ...filters, course_id: e.target.value })} className={control}>
              <option value="">All courses</option>{courses.status === "ready" && courses.data.map((c) => <option key={c.id} value={c.id}>{c.code}</option>)}
            </select>
            <select aria-label="Faculty" value={filters.faculty_membership_id} onChange={(e) => setFilters({ ...filters, faculty_membership_id: e.target.value })} className={control}>
              <option value="">All faculty</option>{faculty.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
            <select aria-label="Room" value={filters.room_id} onChange={(e) => setFilters({ ...filters, room_id: e.target.value })} className={control}>
              <option value="">All rooms</option>{rooms.status === "ready" && rooms.data.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
            <span className="flex-1" />
            {!form && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => { setConflict(null); setForm({ editing: null }); }}>Schedule session</Button>}
          </div>
          {form && shownStart && tz && assignments.status === "ready" && rooms.status === "ready" && (
            <SessionForm
              key={form.editing?.id ?? "new"}
              timeZone={tz}
              assignments={assignments.data}
              rooms={rooms.data.filter((r) => r.status === "active")}
              editing={form.editing}
              defaultDate={shownStart}
              onDone={(changed) => { setForm(null); setConflict(null); if (changed) week.reload(); }}
              onConflict={(c) => { setConflict(c); setWeekOf(utcToZoned(c.start, tz).date); }}
            />
          )}
          {conflict && (
            <p role="alert" className="flex items-start gap-2 border-b border-line bg-danger-soft px-5 py-3 text-sm text-danger sm:px-6">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {conflict.message}. Clashing sessions are highlighted below.
            </p>
          )}
          {week.status === "loading" && <Loading label="Loading timetable…" />}
          {week.status === "error" && <LoadError error={week.error} onRetry={week.reload} />}
          {week.status === "ready" && days.length === 0 && <Empty title="No sessions this week" />}
          {days.map((d) => (
            <div key={d.key}>
              <p className="oc-eyebrow border-b border-line bg-sunken/50 px-5 py-2 sm:px-6">{formatDayKey(d.key, { weekday: "long", day: "numeric", month: "short" })}</p>
              <ul>
                {d.sessions.map((s) => {
                  const clash = conflict ? overlaps(s, conflict) : false;
                  return (
                    <li key={s.id} className={`grid gap-1 border-b border-line px-5 py-3 last:border-b-0 sm:grid-cols-[8.5rem_minmax(0,1fr)_auto] sm:items-center sm:gap-4 sm:px-6 ${clash ? "bg-danger-soft ring-2 ring-danger ring-inset" : ""} ${s.status === "cancelled" ? "opacity-60" : ""}`}>
                      <span className="font-mono text-xs">{formatClock(s.start_at, tz ?? "UTC")}–{formatClock(s.end_at, tz ?? "UTC")}</span>
                      <span className="min-w-0">
                        <span className={`flex items-center gap-2 font-medium ${s.status === "cancelled" ? "line-through" : ""}`}><SubjectMark tone={toneFor(s.subject.code)} className="size-2.5" />{s.subject.code} {s.subject.name}</span>
                        <span className="block text-xs text-ink-muted">{s.faculty.full_name} · {s.room ? [s.room.name, s.room.building].filter(Boolean).join(", ") : "room TBC"}{s.status === "cancelled" ? " · cancelled" : ""}{clash ? " · conflicts" : ""}</span>
                      </span>
                      {s.status === "scheduled" && <Button variant="ghost" className="h-8 px-2" icon={<Pencil className="size-3.5" aria-hidden="true" />} aria-label={`Edit ${s.subject.code} session`} onClick={() => { setConflict(null); setForm({ editing: s }); }} />}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
        <p className="mt-2 font-mono text-[0.6875rem] text-ink-subtle">Times in {tz ?? "the institution's zone"}. Overlapping room or teacher bookings are refused by the server.</p>
      </section>
      <Rooms />
    </div>
  );
}
