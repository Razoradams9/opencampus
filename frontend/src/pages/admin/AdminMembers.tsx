import { ArrowLeft, Copy, MailPlus, Search, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { ConfirmButton } from "../../components/ui/ConfirmButton";
import { Empty, LoadError, Loading } from "../../components/ui/DataState";
import { Button, Select, TextInput } from "../../components/ui/Form";
import { SectionHeading } from "../../components/ui/SectionHeading";
import { ApiError } from "../../lib/api";
import { memberApi, type InvitationCreated, type MemberDetail, type MemberRole, type MemberSummary } from "../../lib/admin/api";
import { formatDateTime } from "../../lib/academic/deadlines";
import { navigate, useLocation } from "../../lib/router";
import { useApi } from "../../lib/useApi";

const ROLE_LABEL: Record<MemberRole, string> = { student: "Student", faculty: "Faculty", college_admin: "Admin" };
const ROLE_TONE: Record<MemberRole, string> = {
  student: "var(--oc-subject-cobalt)",
  faculty: "var(--oc-subject-teal)",
  college_admin: "var(--oc-subject-violet)",
};

function RoleTag({ role }: { role: MemberRole }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-semibold" style={{ color: ROLE_TONE[role] }}>
      <span className="size-2 rounded-full" style={{ background: ROLE_TONE[role] }} aria-hidden="true" />
      {ROLE_LABEL[role]}
    </span>
  );
}

function StatusTag({ status }: { status: string }) {
  return status === "active" ? (
    <span className="text-xs text-ink-subtle">Active</span>
  ) : (
    <span className="rounded-full bg-danger-soft px-2 py-0.5 text-[0.6875rem] font-semibold text-danger">Suspended</span>
  );
}

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

const EVENT_TEXT = {
  joined: (e: MemberDetail["history"][number]) => `Joined as ${e.to_role ? ROLE_LABEL[e.to_role].toLowerCase() : "member"} (${e.via})`,
  role_changed: (e: MemberDetail["history"][number]) => `Role ${e.from_role ? ROLE_LABEL[e.from_role] : "?"} → ${e.to_role ? ROLE_LABEL[e.to_role] : "?"}`,
  suspended: () => "Suspended",
  reactivated: () => "Reactivated",
};

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const member = useApi((signal) => memberApi.get(id, signal), [id]);
  const [error, setError] = useState<string | null>(null);
  if (member.status === "loading") return <Loading label="Loading member…" />;
  if (member.status === "error") return <LoadError error={member.error} onRetry={member.reload} />;
  const m = member.data;
  const act = async (body: { role?: "student" | "faculty"; status?: "active" | "suspended" }) => {
    setError(null);
    try {
      await memberApi.change(m.membership_id, body);
      member.reload();
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not update the member");
    }
  };

  return (
    <article className="oc-reveal space-y-6 px-5 py-5 sm:px-6" aria-labelledby="member-name">
      <header>
        <h3 id="member-name" className="font-display text-2xl leading-tight font-medium">{m.full_name}</h3>
        <p className="text-sm text-ink-muted">{m.email}</p>
        <p className="mt-2 flex flex-wrap items-center gap-3"><RoleTag role={m.role} /><StatusTag status={m.status} /></p>
        <p className="mt-2 font-mono text-[0.6875rem] text-ink-subtle">
          Joined {formatDateTime(m.joined_at)} · {m.last_login_at ? `last sign-in ${formatDateTime(m.last_login_at)}` : "never signed in"}
        </p>
      </header>

      {m.manageable ? (
        <section aria-label="Manage membership" className="space-y-3 rounded-xl bg-sunken/60 px-4 py-4">
          <Select id="member-role" label="Role" value={m.role} onChange={(e) => void act({ role: e.target.value as "student" | "faculty" })} hint="Changes take effect on the member's next request.">
            <option value="student">Student</option>
            <option value="faculty">Faculty</option>
          </Select>
          {m.status === "active" ? (
            <ConfirmButton label="Suspend membership" confirmLabel="Suspend" question={`Suspend ${m.full_name}? They lose access immediately.`} onConfirm={() => act({ status: "suspended" })} />
          ) : (
            <ConfirmButton variant="primary" label="Reactivate membership" confirmLabel="Reactivate" question={`Restore ${m.full_name}'s access?`} onConfirm={() => act({ status: "active" })} />
          )}
          <FormError message={error} />
        </section>
      ) : (
        <p className="rounded-xl bg-sunken/60 px-4 py-3 text-sm text-ink-muted">
          {m.is_self ? "You cannot change your own membership." : "College administrators are managed by your platform operator."}
        </p>
      )}

      {m.enrolments.length > 0 && (
        <section>
          <p className="oc-eyebrow mb-2">Enrolments</p>
          <ul className="space-y-1 text-sm">
            {m.enrolments.map((e) => (
              <li key={e.id} className="flex justify-between gap-3"><span><span className="font-mono text-xs">{e.course_code}</span> {e.academic_year} · {e.academic_period}</span><span className="capitalize text-ink-subtle">{e.status}</span></li>
            ))}
          </ul>
        </section>
      )}
      {m.teaching.length > 0 && (
        <section>
          <p className="oc-eyebrow mb-2">Teaching</p>
          <ul className="space-y-1 text-sm">
            {m.teaching.map((t) => (
              <li key={t.id} className="flex justify-between gap-3"><span><span className="font-mono text-xs">{t.subject_code}</span> {t.subject_name}</span><span className="capitalize text-ink-subtle">{t.status}</span></li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <p className="oc-eyebrow mb-2">History</p>
        {m.history.length === 0 ? (
          <p className="text-sm text-ink-subtle">No recorded changes. (History is recorded from this release onwards.)</p>
        ) : (
          <ol className="relative space-y-3 border-l border-line pl-4">
            {m.history.map((e, i) => (
              <li key={i} className="text-sm">
                <span className="absolute -left-[0.3125rem] mt-1.5 size-2.5 rounded-full bg-accent" aria-hidden="true" />
                <p className="font-medium">{EVENT_TEXT[e.kind](e)}</p>
                <p className="font-mono text-[0.6875rem] text-ink-subtle">{formatDateTime(e.created_at)}{e.actor_name ? ` · ${e.actor_name}` : " · system"}</p>
              </li>
            ))}
          </ol>
        )}
      </section>
    </article>
  );
}

function Invitations() {
  const list = useApi((signal) => memberApi.invitations(signal), []);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"student" | "faculty">("student");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const send = async () => {
    setError(null);
    setBusy(true);
    setCopied(false);
    try {
      setCreated(await memberApi.invite(email, role));
      setEmail("");
      list.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create the invitation");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="inv-title">
      <SectionHeading id="inv-title" title="Invitations" accent="var(--oc-subject-amber)" />
      <div className="oc-panel">
        <form onSubmit={(e) => { e.preventDefault(); void send(); }} className="grid gap-3 border-b border-line bg-sunken/50 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_10rem_auto] sm:items-end sm:px-6">
          <TextInput id="inv-email" label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Select id="inv-role" label="Role" value={role} onChange={(e) => setRole(e.target.value as "student" | "faculty")}>
            <option value="student">Student</option>
            <option value="faculty">Faculty</option>
          </Select>
          <Button type="submit" variant="primary" busy={busy} icon={<MailPlus className="size-4" aria-hidden="true" />}>Invite</Button>
          <div className="sm:col-span-3"><FormError message={error} /></div>
        </form>
        {created && (
          <div role="status" className="oc-reveal space-y-2 border-b border-line px-5 py-4 text-sm sm:px-6">
            <p className="font-medium">
              Invitation created for {created.email}.{" "}
              {created.delivery === "smtp" ? "An email is on its way." : <span className="text-pending">Email is not configured: nothing was sent. Share this link yourself.</span>}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <code className="max-w-full truncate rounded-lg bg-sunken px-2 py-1 font-mono text-xs">{created.accept_url}</code>
              <Button variant="ghost" className="h-8" icon={<Copy className="size-3.5" aria-hidden="true" />} onClick={async () => { await navigator.clipboard?.writeText(created.accept_url); setCopied(true); }}>
                {copied ? "Copied" : "Copy link"}
              </Button>
            </div>
            <p className="text-xs text-ink-subtle">Shown once. Valid for 7 days, single use, only for {created.email}.</p>
          </div>
        )}
        {list.status === "loading" && <Loading label="Loading invitations…" />}
        {list.status === "error" && <LoadError error={list.error} onRetry={list.reload} />}
        {list.status === "ready" && list.data.length === 0 && <p className="px-5 py-5 text-sm text-ink-subtle sm:px-6">No invitations yet.</p>}
        {list.status === "ready" && list.data.length > 0 && (
          <ul>
            {list.data.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line px-5 py-3 last:border-b-0 sm:px-6">
                <span className="min-w-0 flex-1 truncate text-sm font-medium">{i.email}</span>
                <RoleTag role={i.role} />
                <span className={`text-xs font-semibold capitalize ${i.status === "pending" ? "text-pending" : i.status === "accepted" ? "text-success" : "text-ink-subtle"}`}>{i.status}</span>
                <span className="font-mono text-[0.6875rem] text-ink-subtle">{i.status === "pending" ? `expires ${formatDateTime(i.expires_at)}` : formatDateTime(i.accepted_at ?? i.revoked_at ?? i.expires_at)}</span>
                {i.status === "pending" && (
                  <Button variant="danger" className="h-8 px-2.5" onClick={async () => { await memberApi.revoke(i.id); list.reload(); }}>Revoke</Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

export function AdminMembers() {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const selected = params.get("member");
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const query = useDebounced(q);
  const list = useApi((signal) => memberApi.list({ q: query, role, status }, signal), [query, role, status]);
  const open = (id: string | null) => navigate(id ? `/admin/members?member=${id}` : "/admin/members", { replace: true });

  return (
    <div className="space-y-10">
      <section aria-labelledby="members-title">
        <SectionHeading id="members-title" title="Members" accent="var(--oc-accent)" meta={list.status === "ready" ? `${list.data.length} shown` : undefined} />
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className={`oc-panel ${selected ? "max-lg:hidden" : ""}`}>
            <div className="grid gap-3 border-b border-line px-5 py-4 sm:grid-cols-[minmax(0,1fr)_9rem_9rem] sm:px-6">
              <div className="relative">
                <label htmlFor="member-q" className="sr-only">Search members</label>
                <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-subtle" aria-hidden="true" />
                <input id="member-q" type="search" placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} className="h-10 w-full rounded-xl border border-line-strong bg-surface pr-3 pl-9 text-sm focus:border-accent focus:outline-none" />
              </div>
              <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)} className="h-10 rounded-xl border border-line-strong bg-surface px-3 text-sm focus:border-accent focus:outline-none">
                <option value="">All roles</option><option value="student">Students</option><option value="faculty">Faculty</option><option value="college_admin">Admins</option>
              </select>
              <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="h-10 rounded-xl border border-line-strong bg-surface px-3 text-sm focus:border-accent focus:outline-none">
                <option value="">Any status</option><option value="active">Active</option><option value="suspended">Suspended</option>
              </select>
            </div>
            {list.status === "loading" && <Loading label="Loading members…" />}
            {list.status === "error" && <LoadError error={list.error} onRetry={list.reload} />}
            {list.status === "ready" && list.data.length === 0 && <Empty title="No members match">Try another search or filter.</Empty>}
            {list.status === "ready" && list.data.length > 0 && (
              <table className="w-full text-left text-sm">
                <caption className="sr-only">Members of your institution</caption>
                <thead className="hidden sm:table-header-group">
                  <tr className="border-b border-line text-[0.6875rem] tracking-wide text-ink-subtle uppercase">
                    <th scope="col" className="px-6 py-2 font-medium">Name</th>
                    <th scope="col" className="px-3 py-2 font-medium">Role</th>
                    <th scope="col" className="px-3 py-2 font-medium">Status</th>
                    <th scope="col" className="hidden px-6 py-2 font-medium xl:table-cell">Joined</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.map((m: MemberSummary) => (
                    <tr key={m.membership_id} className={`border-b border-line last:border-b-0 ${m.membership_id === selected ? "bg-accent-soft/60" : "hover:bg-sunken/60"}`}>
                      <td className="px-5 py-3 sm:px-6">
                        <button type="button" onClick={() => open(m.membership_id)} className="text-left">
                          <span className="block font-medium hover:text-accent">{m.full_name}</span>
                          <span className="block text-xs text-ink-subtle">{m.email}</span>
                          <span className="mt-1 flex gap-3 sm:hidden"><RoleTag role={m.role} /><StatusTag status={m.status} /></span>
                        </button>
                      </td>
                      <td className="hidden px-3 py-3 sm:table-cell"><RoleTag role={m.role} /></td>
                      <td className="hidden px-3 py-3 sm:table-cell"><StatusTag status={m.status} /></td>
                      <td className="hidden px-6 py-3 font-mono text-xs text-ink-subtle xl:table-cell">{new Date(m.joined_at).toLocaleDateString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className={`oc-panel self-start ${selected ? "" : "max-lg:hidden"}`}>
            {selected ? (
              <>
                <button type="button" onClick={() => open(null)} className="flex items-center gap-1.5 px-5 pt-4 text-sm font-medium text-accent lg:hidden"><ArrowLeft className="size-4" aria-hidden="true" /> All members</button>
                <Detail key={selected} id={selected} onChanged={list.reload} />
              </>
            ) : (
              <div className="px-6 py-10 text-center text-sm text-ink-subtle">
                <UserRound className="mx-auto mb-2 size-6" aria-hidden="true" /> Select a member to see their record and history.
              </div>
            )}
          </div>
        </div>
      </section>
      <Invitations />
    </div>
  );
}
