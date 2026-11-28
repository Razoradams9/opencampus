import { Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { Empty, LoadError, Loading } from "../../components/ui/DataState";
import { Button, Select, TextInput } from "../../components/ui/Form";
import { SectionHeading } from "../../components/ui/SectionHeading";
import { SubjectMark } from "../../components/ui/SubjectMark";
import { ApiError } from "../../lib/api";
import { academicAdmin } from "../../lib/admin/academic";
import { adminApi, memberApi } from "../../lib/admin/api";
import { toneFor } from "../../lib/academic/format";
import { useApi } from "../../lib/useApi";

function AssignForm({ onDone }: { onDone: (changed: boolean) => void }) {
  const settings = useApi((signal) => adminApi.settings(signal), []);
  const faculty = useApi((signal) => memberApi.list({ role: "faculty", status: "active" }, signal), []);
  const subjects = useApi(async (signal) => {
    const courses = (await academicAdmin.courses(signal)).filter((c) => c.status === "active");
    const lists = await Promise.all(courses.map(async (c) => (await academicAdmin.subjects(c.id, signal)).filter((s) => s.status === "active").map((s) => ({ s, c }))));
    return lists.flat();
  }, []);
  const [f, setF] = useState({ faculty: "", subject: "", year: "", period: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (settings.status !== "ready" || faculty.status !== "ready" || subjects.status !== "ready") return <Loading label="Loading faculty and subjects…" />;
  const year = f.year || settings.data.current_academic_year || "";
  const period = f.period || settings.data.current_academic_period || "";
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await academicAdmin.assign({ faculty_membership_id: f.faculty, subject_id: f.subject, academic_year: year, academic_period: period });
      onDone(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create the assignment");
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal grid gap-4 border-b border-line bg-sunken/60 px-5 py-5 sm:grid-cols-2 sm:px-6 xl:grid-cols-[1fr_1.4fr_8rem_10rem]" aria-label="Assign faculty">
      <Select id="fa-faculty" label="Faculty member" required value={f.faculty} onChange={(e) => setF({ ...f, faculty: e.target.value })}>
        <option value="" disabled>Choose…</option>
        {faculty.data.map((m) => <option key={m.membership_id} value={m.membership_id}>{m.full_name}</option>)}
      </Select>
      <Select id="fa-subject" label="Subject" required value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} hint="The course is taken from the subject.">
        <option value="" disabled>Choose…</option>
        {subjects.data.map(({ s, c }) => <option key={s.id} value={s.id}>{c.code} · {s.code} {s.name} (sem {s.semester})</option>)}
      </Select>
      <TextInput id="fa-year" label="Year" required placeholder="2026-27" value={year} onChange={(e) => setF({ ...f, year: e.target.value })} />
      <TextInput id="fa-period" label="Period" required value={period} onChange={(e) => setF({ ...f, period: e.target.value })} />
      <div className="sm:col-span-2 xl:col-span-4">
        <FormError message={error} />
        <div className="mt-2 flex gap-2"><Button type="submit" variant="primary" busy={busy}>Assign</Button><Button variant="ghost" onClick={() => onDone(false)}>Cancel</Button></div>
      </div>
    </form>
  );
}

export function AdminFaculty() {
  const [status, setStatus] = useState("active");
  const list = useApi((signal) => academicAdmin.assignments({ status: status || undefined }, signal), [status]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Responsibilities: group by faculty member, show their load.
  const groups = useMemo(() => {
    const m = new Map<string, { name: string; items: NonNullable<typeof list.data> }>();
    if (list.status === "ready") for (const a of list.data) {
      const g = m.get(a.faculty.membership_id) ?? { name: a.faculty.full_name, items: [] };
      g.items.push(a);
      m.set(a.faculty.membership_id, g);
    }
    return [...m.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name));
  }, [list]);
  const maxLoad = Math.max(1, ...groups.map(([, g]) => g.items.reduce((n, a) => n + a.subject.credits, 0)));

  return (
    <section aria-labelledby="fa-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <SectionHeading id="fa-title" title="Teaching responsibilities" accent="var(--oc-subject-teal)" className="mb-0" />
        <div className="flex items-center gap-2">
          <select aria-label="Assignment status" value={status} onChange={(e) => setStatus(e.target.value)} className="h-10 rounded-xl border border-line-strong bg-surface px-3 text-sm">
            <option value="active">Active</option><option value="ended">Ended</option><option value="">All</option>
          </select>
          {!adding && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setAdding(true)}>Assign faculty</Button>}
        </div>
      </div>
      <div className="oc-panel">
        {adding && <AssignForm onDone={(changed) => { setAdding(false); if (changed) list.reload(); }} />}
        <FormError message={error} />
        {list.status === "loading" && <Loading label="Loading assignments…" />}
        {list.status === "error" && <LoadError error={list.error} onRetry={list.reload} />}
        {list.status === "ready" && groups.length === 0 && <Empty title="No teaching assignments" />}
        <ul>
          {groups.map(([id, g]) => {
            const credits = g.items.reduce((n, a) => n + a.subject.credits, 0);
            return (
              <li key={id} className="border-b border-line px-5 py-4 last:border-b-0 sm:px-6">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-display text-lg font-medium">{g.name}</p>
                  <p className="font-mono text-xs text-ink-subtle">{g.items.length} subjects · {credits} credits</p>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-sunken" role="img" aria-label={`Teaching load ${credits} credits`}>
                  <div className="h-full rounded-full bg-subject-teal transition-[width] duration-500" style={{ width: `${(credits / maxLoad) * 100}%` }} />
                </div>
                <ul className="mt-3 space-y-1.5">
                  {g.items.map((a) => (
                    <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                      <SubjectMark tone={toneFor(a.subject.code)} className="size-2.5" />
                      <span className="font-mono text-xs">{a.course.code} · {a.subject.code}</span>
                      <span className="min-w-0 flex-1">{a.subject.name}</span>
                      <span className="text-xs text-ink-subtle">{a.academic_year} · {a.academic_period}</span>
                      {a.status === "active" ? (
                        <Button variant="danger" className="h-7 px-2 text-xs" onClick={async () => {
                          setError(null);
                          try { await academicAdmin.endAssignment(a.id); list.reload(); } catch (e) { setError(e instanceof ApiError ? e.message : "Could not end the assignment"); }
                        }}>End</Button>
                      ) : <span className="text-xs text-ink-subtle">ended</span>}
                    </li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
