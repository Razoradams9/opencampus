import { Plus, X } from "lucide-react";
import { useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { Empty, LoadError, Loading } from "../../components/ui/DataState";
import { Button, Select, TextInput } from "../../components/ui/Form";
import { ApiError } from "../../lib/api";
import { academicAdmin } from "../../lib/admin/academic";
import { adminApi, memberApi } from "../../lib/admin/api";
import type { Enrolment, EnrolmentStatus } from "../../lib/academic/types";
import { navigate, useLocation } from "../../lib/router";
import { useApi } from "../../lib/useApi";

// Mirrors the backend's allowed transitions (it enforces them regardless).
const NEXT: Record<EnrolmentStatus, EnrolmentStatus[]> = {
  active: ["suspended", "withdrawn", "completed"],
  suspended: ["active", "withdrawn"],
  withdrawn: [],
  completed: [],
};
const STATUS_STYLE: Record<EnrolmentStatus, string> = {
  active: "bg-success-soft text-success",
  suspended: "bg-pending-soft text-pending",
  withdrawn: "bg-sunken text-ink-subtle",
  completed: "bg-accent-soft text-accent",
};

function EnrolForm({ defaults, onDone }: { defaults: { year: string; period: string }; onDone: (changed: boolean) => void }) {
  const courses = useApi((signal) => academicAdmin.courses(signal), []);
  const students = useApi((signal) => memberApi.list({ role: "student", status: "active" }, signal), []);
  const [f, setF] = useState({ student: "", course: "", year: defaults.year, period: defaults.period });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  if (courses.status !== "ready" || students.status !== "ready") return <Loading label="Loading students and courses…" />;
  const activeCourses = courses.data.filter((c) => c.status === "active");
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await academicAdmin.enrol({ student_membership_id: f.student, course_id: f.course, academic_year: f.year, academic_period: f.period });
      onDone(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not enrol the student");
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal grid gap-4 border-b border-line bg-sunken/60 px-5 py-5 sm:grid-cols-2 sm:px-6 xl:grid-cols-[1fr_1fr_8rem_10rem]" aria-label="Enrol a student">
      <Select id="en-student" label="Student" required value={f.student} onChange={(e) => set("student", e.target.value)}>
        <option value="" disabled>Choose a student…</option>
        {students.data.map((s) => <option key={s.membership_id} value={s.membership_id}>{s.full_name} · {s.email}</option>)}
      </Select>
      <Select id="en-course" label="Course" required value={f.course} onChange={(e) => set("course", e.target.value)}>
        <option value="" disabled>Choose a course…</option>
        {activeCourses.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
      </Select>
      <TextInput id="en-year" label="Year" required placeholder="2026-27" value={f.year} onChange={(e) => set("year", e.target.value)} />
      <TextInput id="en-period" label="Period" required maxLength={40} value={f.period} onChange={(e) => set("period", e.target.value)} />
      <div className="sm:col-span-2 xl:col-span-4">
        <FormError message={error} />
        <div className="mt-2 flex gap-2"><Button type="submit" variant="primary" busy={busy}>Enrol</Button><Button variant="ghost" onClick={() => onDone(false)}>Cancel</Button></div>
      </div>
    </form>
  );
}

function StatusControl({ e, onChanged }: { e: Enrolment; onChanged: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const options = NEXT[e.status];
  return (
    <div>
      <span className={`inline-block rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold capitalize ${STATUS_STYLE[e.status]}`}>{e.status}</span>
      {options.length > 0 && (
        <select
          aria-label={`Change status for ${e.student.full_name}`}
          value=""
          onChange={async (ev) => {
            const next = ev.target.value as EnrolmentStatus;
            if (!next) return;
            if ((next === "withdrawn" || next === "completed") && !window.confirm(`Mark ${e.student.full_name} as ${next}? This is final.`)) return;
            setError(null);
            try {
              await academicAdmin.setEnrolmentStatus(e.id, next);
              onChanged();
            } catch (err) {
              setError(err instanceof ApiError ? err.message : "Could not change status");
            }
          }}
          className="ml-2 h-7 rounded-lg border border-line-strong bg-surface px-1.5 text-xs"
        >
          <option value="">Change…</option>
          {options.map((o) => <option key={o} value={o} className="capitalize">{o}</option>)}
        </select>
      )}
      {error && <p role="alert" className="mt-1 text-xs text-danger">{error}</p>}
    </div>
  );
}

export function AdminEnrolments() {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const student = params.get("student") ?? "";
  const settings = useApi((signal) => adminApi.settings(signal), []);
  const courses = useApi((signal) => academicAdmin.courses(signal), []);
  const [filters, setFilters] = useState({ course_id: "", academic_year: "", academic_period: "", status: "" });
  const list = useApi((signal) => academicAdmin.enrolments({ ...filters, student_membership_id: student || undefined }, signal), [JSON.stringify(filters), student]);
  const [adding, setAdding] = useState(false);
  const setF = (k: keyof typeof filters, v: string) => setFilters((x) => ({ ...x, [k]: v }));
  const studentName = list.status === "ready" && student ? list.data[0]?.student.full_name : null;
  const control = "h-10 rounded-xl border border-line-strong bg-surface px-3 text-sm focus:border-accent focus:outline-none";

  return (
    <div className="oc-panel">
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-4 sm:px-6">
        <select aria-label="Course" value={filters.course_id} onChange={(e) => setF("course_id", e.target.value)} className={control}>
          <option value="">All courses</option>
          {courses.status === "ready" && courses.data.map((c) => <option key={c.id} value={c.id}>{c.code}</option>)}
        </select>
        <input aria-label="Academic year" placeholder="Year (2026-27)" value={filters.academic_year} onChange={(e) => setF("academic_year", e.target.value)} className={`${control} w-36`} />
        <input aria-label="Academic period" placeholder="Period" value={filters.academic_period} onChange={(e) => setF("academic_period", e.target.value)} className={`${control} w-36`} />
        <select aria-label="Status" value={filters.status} onChange={(e) => setF("status", e.target.value)} className={control}>
          <option value="">Any status</option>{(["active", "suspended", "withdrawn", "completed"] as const).map((s) => <option key={s} value={s} className="capitalize">{s}</option>)}
        </select>
        <span className="flex-1" />
        {!adding && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setAdding(true)}>Enrol student</Button>}
      </div>
      {student && (
        <p className="flex items-center gap-2 border-b border-line bg-accent-soft/50 px-5 py-2 text-sm sm:px-6">
          Showing {studentName ?? "one student"}'s enrolment history
          <button type="button" onClick={() => navigate("/admin/enrolments", { replace: true })} className="inline-flex items-center gap-1 rounded px-1.5 text-accent hover:bg-surface"><X className="size-3.5" aria-hidden="true" /> Clear</button>
        </p>
      )}
      {adding && settings.status === "ready" && (
        <EnrolForm defaults={{ year: settings.data.current_academic_year ?? "", period: settings.data.current_academic_period ?? "" }} onDone={(changed) => { setAdding(false); if (changed) list.reload(); }} />
      )}
      {list.status === "loading" && <Loading label="Loading enrolments…" />}
      {list.status === "error" && <LoadError error={list.error} onRetry={list.reload} />}
      {list.status === "ready" && list.data.length === 0 && <Empty title="No enrolments match" />}
      {list.status === "ready" && list.data.length > 0 && (
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Enrolments</caption>
          <thead className="hidden md:table-header-group">
            <tr className="border-b border-line text-[0.6875rem] tracking-wide text-ink-subtle uppercase">
              <th scope="col" className="px-6 py-2 font-medium">Student</th><th scope="col" className="px-3 py-2 font-medium">Course</th>
              <th scope="col" className="px-3 py-2 font-medium">Period</th><th scope="col" className="px-6 py-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((e) => (
              <tr key={e.id} className="border-b border-line align-top last:border-b-0 max-md:grid max-md:gap-1 max-md:px-5 max-md:py-3">
                <td className="md:px-6 md:py-3">
                  <button type="button" onClick={() => navigate(`/admin/enrolments?student=${e.student.membership_id}`, { replace: true })} className="text-left font-medium hover:text-accent">{e.student.full_name}</button>
                  <span className="block text-xs text-ink-subtle">{e.student.email}</span>
                </td>
                <td className="md:px-3 md:py-3"><span className="font-mono text-xs">{e.course.code}</span> <span className="text-ink-muted">{e.course.name}</span></td>
                <td className="md:px-3 md:py-3 text-ink-muted">{e.academic_year} · {e.academic_period}</td>
                <td className="md:px-6 md:py-3"><StatusControl e={e} onChanged={list.reload} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
