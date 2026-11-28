import { Archive, Pencil, Plus, RotateCcw } from "lucide-react";
import { useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { ConfirmButton } from "../../components/ui/ConfirmButton";
import { Empty, LoadError, Loading } from "../../components/ui/DataState";
import { Button, Select, StatusChip, TextArea, TextInput } from "../../components/ui/Form";
import { SubjectMark } from "../../components/ui/SubjectMark";
import { ApiError } from "../../lib/api";
import { academicAdmin, type CourseInput, type SubjectInput } from "../../lib/admin/academic";
import { toneFor } from "../../lib/academic/format";
import { DEGREE_LABEL, type Course, type DegreeLevel, type Subject } from "../../lib/academic/types";
import { navigate, useLocation } from "../../lib/router";
import { useApi } from "../../lib/useApi";

const blank = (v: string) => (v.trim() ? v.trim() : null);
const errorText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

function CourseForm({ course, onDone }: { course: Course | null; onDone: (saved: Course | null) => void }) {
  const [f, setF] = useState({ name: course?.name ?? "", code: course?.code ?? "", description: course?.description ?? "", degree_level: (course?.degree_level ?? "bachelor") as DegreeLevel, duration_semesters: String(course?.duration_semesters ?? 6) });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    setError(null);
    const body: CourseInput = { name: f.name, code: f.code, description: blank(f.description), degree_level: f.degree_level, duration_semesters: Number(f.duration_semesters) };
    try {
      onDone(course ? await academicAdmin.updateCourse(course.id, body) : await academicAdmin.createCourse(body));
    } catch (e) {
      setError(errorText(e, "Could not save the course"));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal space-y-4 border-b border-line bg-sunken/60 px-5 py-5 sm:px-6" aria-label={course ? "Edit course" : "New course"}>
      <p className="oc-eyebrow">{course ? `Edit ${course.code}` : "New course"}</p>
      <div className="grid gap-4 sm:grid-cols-[1fr_9rem]">
        <TextInput id="c-name" label="Name" required maxLength={200} value={f.name} onChange={(e) => set("name", e.target.value)} />
        <TextInput id="c-code" label="Code" required maxLength={32} value={f.code} onChange={(e) => set("code", e.target.value)} hint="Letters, digits, . _ -" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Select id="c-level" label="Degree level" value={f.degree_level} onChange={(e) => set("degree_level", e.target.value)}>
          {(Object.keys(DEGREE_LABEL) as DegreeLevel[]).map((d) => <option key={d} value={d}>{DEGREE_LABEL[d]}</option>)}
        </Select>
        <TextInput id="c-sem" label="Duration (semesters)" type="number" min={1} max={20} required value={f.duration_semesters} onChange={(e) => set("duration_semesters", e.target.value)} />
      </div>
      <TextArea id="c-desc" label="Description" rows={2} maxLength={4000} value={f.description} onChange={(e) => set("description", e.target.value)} />
      <FormError message={error} />
      <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy}>{course ? "Save course" : "Create course"}</Button><Button variant="ghost" onClick={() => onDone(null)}>Cancel</Button></div>
    </form>
  );
}

function SubjectForm({ course, subject, onDone }: { course: Course; subject: Subject | null; onDone: (changed: boolean) => void }) {
  const [f, setF] = useState({ name: subject?.name ?? "", code: subject?.code ?? "", description: subject?.description ?? "", semester: String(subject?.semester ?? 1), credits: String(subject?.credits ?? 4) });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    setError(null);
    const body: SubjectInput = { name: f.name, code: f.code, description: blank(f.description), semester: Number(f.semester), credits: Number(f.credits) };
    try {
      if (subject) await academicAdmin.updateSubject(subject.id, body);
      else await academicAdmin.createSubject(course.id, body);
      onDone(true);
    } catch (e) {
      setError(errorText(e, "Could not save the subject"));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal space-y-4 rounded-xl bg-sunken/60 px-4 py-4" aria-label={subject ? "Edit subject" : "New subject"}>
      <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
        <TextInput id="s-name" label="Subject name" required maxLength={200} value={f.name} onChange={(e) => set("name", e.target.value)} />
        <TextInput id="s-code" label="Code" required maxLength={32} value={f.code} onChange={(e) => set("code", e.target.value)} />
      </div>
      <div className="grid grid-cols-2 gap-4">
        <TextInput id="s-sem" label={`Semester (1–${course.duration_semesters})`} type="number" min={1} max={course.duration_semesters} required value={f.semester} onChange={(e) => set("semester", e.target.value)} />
        <TextInput id="s-cr" label="Credits" type="number" min={0.5} max={99} step={0.5} required value={f.credits} onChange={(e) => set("credits", e.target.value)} />
      </div>
      <FormError message={error} />
      <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy}>{subject ? "Save subject" : "Add subject"}</Button><Button variant="ghost" onClick={() => onDone(false)}>Cancel</Button></div>
    </form>
  );
}

/** Course structure as a semester spine: one column per semester, credits totalled. */
function Structure({ course, onCourseChanged }: { course: Course; onCourseChanged: () => void }) {
  const subjects = useApi((signal) => academicAdmin.subjects(course.id, signal), [course.id]);
  const [editing, setEditing] = useState<{ subject: Subject | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const semesters = Array.from({ length: course.duration_semesters }, (_, i) => i + 1);
  const list = subjects.status === "ready" ? subjects.data : [];
  const active = list.filter((s) => s.status === "active");
  const totalCredits = active.reduce((n, s) => n + s.credits, 0);
  const toggle = async (s: Subject) => {
    setError(null);
    try {
      await academicAdmin.setSubjectStatus(s.id, s.status === "active" ? "archive" : "restore");
      subjects.reload();
    } catch (e) {
      setError(errorText(e, "Could not change the subject"));
    }
  };

  return (
    <section className="space-y-4" aria-labelledby="structure-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-xs text-ink-subtle">{course.code} · {DEGREE_LABEL[course.degree_level]} · {course.duration_semesters} semesters · <StatusChip status={course.status} /></p>
          <h3 id="structure-title" className="font-display text-[1.75rem] leading-tight font-medium">{course.name}</h3>
          <p className="text-sm text-ink-muted">{active.length} active {active.length === 1 ? "subject" : "subjects"} · {totalCredits} credits</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {course.status === "active" && !editing && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setEditing({ subject: null })}>Add subject</Button>}
          {course.status === "active" ? (
            <ConfirmButton label="Archive course" confirmLabel="Archive" question="Archive? Students stop seeing it; history is kept." onConfirm={async () => { await academicAdmin.setCourseStatus(course.id, "archive"); onCourseChanged(); }} />
          ) : (
            <Button icon={<RotateCcw className="size-4" aria-hidden="true" />} onClick={async () => { await academicAdmin.setCourseStatus(course.id, "restore"); onCourseChanged(); }}>Restore course</Button>
          )}
        </div>
      </div>
      {editing && <SubjectForm key={editing.subject?.id ?? "new"} course={course} subject={editing.subject} onDone={(changed) => { setEditing(null); if (changed) subjects.reload(); }} />}
      <FormError message={error} />
      {subjects.status === "loading" && <Loading label="Loading subjects…" />}
      {subjects.status === "error" && <LoadError error={subjects.error} onRetry={subjects.reload} />}
      {subjects.status === "ready" && (
        <ol className="oc-scroll-x -mx-4 flex gap-3 px-4 pb-2 sm:mx-0 sm:px-0">
          {semesters.map((n) => {
            const items = list.filter((s) => s.semester === n);
            const credits = items.filter((s) => s.status === "active").reduce((t, s) => t + s.credits, 0);
            return (
              <li key={n} className="w-60 shrink-0 rounded-xl bg-surface shadow-e1 ring-1 ring-line">
                <p className="flex items-baseline justify-between border-b border-line px-3 py-2">
                  <span className="font-display text-lg font-medium">Sem {n}</span>
                  <span className="font-mono text-xs text-ink-subtle">{credits} cr</span>
                </p>
                <ul className="space-y-1.5 p-2">
                  {items.length === 0 && <li className="px-2 py-3 text-xs text-ink-subtle">No subjects</li>}
                  {items.map((s) => (
                    <li key={s.id} className={`group rounded-lg px-2.5 py-2 ${s.status === "archived" ? "opacity-60" : "bg-sunken/60"}`}>
                      <p className="flex items-start gap-2 text-sm font-medium"><SubjectMark tone={toneFor(s.code)} className="mt-1 size-2.5" /><span className="flex-1">{s.name}</span></p>
                      <p className="mt-0.5 flex items-center justify-between font-mono text-[0.6875rem] text-ink-subtle">
                        <span>{s.code} · {s.credits} cr{s.status === "archived" ? " · archived" : ""}</span>
                        <span className="flex gap-0.5">
                          {s.status === "active" && <button type="button" onClick={() => setEditing({ subject: s })} className="rounded p-1 hover:bg-surface hover:text-accent" aria-label={`Edit ${s.name}`}><Pencil className="size-3" aria-hidden="true" /></button>}
                          <button type="button" onClick={() => void toggle(s)} className="rounded p-1 hover:bg-surface hover:text-accent" aria-label={`${s.status === "active" ? "Archive" : "Restore"} ${s.name}`}>{s.status === "active" ? <Archive className="size-3" aria-hidden="true" /> : <RotateCcw className="size-3" aria-hidden="true" />}</button>
                        </span>
                      </p>
                    </li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export function AdminCourses() {
  const { search } = useLocation();
  const selectedId = new URLSearchParams(search).get("course");
  const courses = useApi((signal) => academicAdmin.courses(signal), []);
  const [form, setForm] = useState<{ course: Course | null } | null>(null);
  const list = courses.status === "ready" ? courses.data : [];
  const selected = list.find((c) => c.id === selectedId) ?? list[0] ?? null;
  const select = (id: string) => navigate(`/admin/courses?course=${id}`, { replace: true });

  return (
    <div className="grid gap-6 lg:grid-cols-[19rem_minmax(0,1fr)] lg:gap-8">
      <div className="oc-panel self-start">
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <p className="oc-eyebrow">Courses</p>
          <Button variant="ghost" className="h-8 px-2.5" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setForm({ course: null })}>New</Button>
        </div>
        {form && <CourseForm key={form.course?.id ?? "new"} course={form.course} onDone={(saved) => { setForm(null); if (saved) { courses.reload(); select(saved.id); } }} />}
        {courses.status === "loading" && <Loading label="Loading courses…" />}
        {courses.status === "error" && <LoadError error={courses.error} onRetry={courses.reload} />}
        {courses.status === "ready" && list.length === 0 && !form && <Empty title="No courses yet">Create your first course to add subjects.</Empty>}
        <ul>
          {list.map((c) => (
            <li key={c.id} className="border-b border-line last:border-b-0">
              <div className={`flex items-center gap-2 px-5 py-3 ${c.id === selected?.id ? "bg-accent-soft/60" : "hover:bg-sunken/60"}`}>
                <button type="button" onClick={() => select(c.id)} aria-current={c.id === selected?.id ? "true" : undefined} className="min-w-0 flex-1 text-left">
                  <span className={`block truncate font-medium ${c.status === "archived" ? "text-ink-subtle line-through" : ""}`}>{c.name}</span>
                  <span className="block font-mono text-[0.6875rem] text-ink-subtle">{c.code} · {c.duration_semesters} sem</span>
                </button>
                <button type="button" onClick={() => setForm({ course: c })} className="rounded p-1.5 text-ink-subtle hover:bg-surface hover:text-accent" aria-label={`Edit ${c.name}`}><Pencil className="size-3.5" aria-hidden="true" /></button>
              </div>
            </li>
          ))}
        </ul>
      </div>
      <div className="min-w-0">{selected ? <Structure key={selected.id + selected.updated_at} course={selected} onCourseChanged={courses.reload} /> : null}</div>
    </div>
  );
}
