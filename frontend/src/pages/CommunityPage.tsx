import { ArrowLeft, Lock, MessagesSquare, Pin, Plus } from "lucide-react";
import { useState } from "react";
import { FormError } from "../components/auth/FormControls";
import { ConfirmButton } from "../components/ui/ConfirmButton";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { Button, Select, TextArea, TextInput } from "../components/ui/Form";
import { SectionHeading } from "../components/ui/SectionHeading";
import { SubjectMark } from "../components/ui/SubjectMark";
import { ApiError } from "../lib/api";
import { communityApi, type Author, type Community, type CommunityKind, type Reply, type Thread } from "../lib/community/api";
import { loadMySubjects } from "../lib/academic/mySubjects";
import { academicApi } from "../lib/academic/api";
import { toneFor } from "../lib/academic/format";
import type { ActiveInstitution } from "../lib/auth/types";
import { Link, navigate, useLocation } from "../lib/router";
import { useApi } from "../lib/useApi";

const err = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

function Byline({ a, at, edited }: { a: Author; at: string; edited?: string | null }) {
  return (
    <p className="text-xs text-ink-subtle">
      <span className="font-semibold text-ink">{a.full_name}</span>
      {a.role !== "student" && <span className="ml-1.5 rounded bg-accent-soft px-1.5 py-px text-[0.625rem] font-semibold tracking-wide text-accent uppercase">{a.role === "faculty" ? "Faculty" : "Admin"}</span>}
      <span className="ml-1.5 font-mono">{when(at)}</span>
      {edited && <span className="ml-1.5 italic">edited</span>}
    </p>
  );
}

function StatusTag({ status }: { status: Community["status"] }) {
  if (status === "active") return null;
  return <span className={`rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold capitalize ${status === "locked" ? "bg-pending-soft text-pending" : "bg-sunken text-ink-subtle"}`}>{status}</span>;
}

// ---- Directory -----------------------------------------------------------------------------

function NewCommunity({ institution, onDone }: { institution: ActiveInstitution; onDone: (c: Community | null) => void }) {
  const admin = institution.role === "college_admin";
  const subjects = useApi((s) => loadMySubjects(institution.role, s), [institution.role]);
  const courses = useApi((s) => (admin ? academicApi.courses(s) : Promise.resolve([])), [admin]);
  const [kind, setKind] = useState<CommunityKind>(admin ? "institution" : "subject");
  const [target, setTarget] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await communityApi.create({ name, description: description.trim() || null, kind, ...(kind === "course" ? { course_id: target } : kind === "subject" ? { subject_id: target } : {}) }));
    } catch (e) {
      setError(err(e, "Could not create the community"));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="oc-reveal grid gap-4 rounded-2xl bg-surface px-5 py-5 shadow-e1 ring-1 ring-line sm:grid-cols-2" aria-label="New community">
      <Select id="cm-kind" label="For" value={kind} onChange={(e) => { setKind(e.target.value as CommunityKind); setTarget(""); }}>
        {admin && <option value="institution">The whole institution</option>}
        {admin && <option value="course">A course</option>}
        <option value="subject">A subject</option>
      </Select>
      {kind !== "institution" && (
        <Select id="cm-target" label={kind === "course" ? "Course" : "Subject"} required value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="" disabled>Choose…</option>
          {kind === "course" && courses.status === "ready" && courses.data.filter((c) => c.status === "active").map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
          {kind === "subject" && subjects.status === "ready" && subjects.data.map((s) => <option key={s.subject.id} value={s.subject.id}>{s.subject.code} · {s.subject.name}</option>)}
        </Select>
      )}
      <TextInput id="cm-name" label="Name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      <TextArea id="cm-desc" label="What is it for? (optional)" rows={2} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
      <div className="sm:col-span-2"><FormError message={error} /><div className="mt-2 flex gap-2"><Button type="submit" variant="primary" busy={busy}>Create community</Button><Button variant="ghost" onClick={() => onDone(null)}>Cancel</Button></div></div>
    </form>
  );
}

const GROUPS: { kind: CommunityKind; title: string; accent: string }[] = [
  { kind: "subject", title: "Your subjects", accent: "var(--oc-subject-teal)" },
  { kind: "course", title: "Your courses", accent: "var(--oc-subject-cobalt)" },
  { kind: "institution", title: "Across the institution", accent: "var(--oc-subject-violet)" },
];

function Directory({ institution }: { institution: ActiveInstitution }) {
  const [archived, setArchived] = useState(false);
  const list = useApi((s) => communityApi.list(archived, s), [archived]);
  const [creating, setCreating] = useState(false);
  const canCreate = institution.role !== "student";
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="inline-flex items-center gap-2 text-sm text-ink-muted"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} className="size-4 accent-(--oc-accent)" /> Show archived</label>
        {canCreate && !creating && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setCreating(true)}>New community</Button>}
      </div>
      {creating && <NewCommunity institution={institution} onDone={(c) => { setCreating(false); if (c) navigate(`/community?c=${c.id}`); }} />}
      {list.status === "loading" && <div className="oc-panel"><Loading label="Loading communities…" /></div>}
      {list.status === "error" && <div className="oc-panel"><LoadError error={list.error} onRetry={list.reload} /></div>}
      {list.status === "ready" && list.data.length === 0 && <div className="oc-panel"><Empty title="No communities yet">{canCreate ? "Start one for a subject you teach." : "Your teachers and administrators create communities for your subjects and courses."}</Empty></div>}
      {list.status === "ready" && GROUPS.map((g) => {
        const items = list.data.filter((c) => c.kind === g.kind);
        if (!items.length) return null;
        return (
          <section key={g.kind} aria-labelledby={`cg-${g.kind}`}>
            <SectionHeading id={`cg-${g.kind}`} title={g.title} accent={g.accent} meta={items.length} />
            <ul className="oc-panel">
              {items.map((c) => (
                <li key={c.id} className="border-b border-line last:border-b-0">
                  <Link to={`/community?c=${c.id}`} className="oc-reveal flex items-start gap-4 px-5 py-4 transition-colors hover:bg-sunken/60 sm:px-6">
                    {c.subject ? <SubjectMark tone={toneFor(c.subject.code)} className="mt-1.5 size-3" /> : <MessagesSquare className="mt-1 size-4 text-ink-subtle" aria-hidden="true" />}
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2"><span className="font-display text-lg leading-snug font-medium">{c.name}</span><StatusTag status={c.status} /></span>
                      {c.description && <span className="block text-sm text-ink-muted">{c.description}</span>}
                      <span className="block font-mono text-[0.6875rem] text-ink-subtle">{c.subject ? `${c.subject.code} · ` : c.course ? `${c.course.code} · ` : ""}{c.thread_count} discussions{c.last_activity_at ? ` · active ${when(c.last_activity_at)}` : ""}</span>
                    </span>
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

// ---- Community feed ------------------------------------------------------------------------

function Feed({ id }: { id: string }) {
  const community = useApi((s) => communityApi.get(id, s), [id]);
  const threads = useApi((s) => communityApi.threads(id, s), [id]);
  const [composing, setComposing] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (community.status === "loading") return <div className="oc-panel"><Loading label="Loading community…" /></div>;
  if (community.status === "error") return <div className="oc-panel"><LoadError error={community.error} onRetry={community.reload} /></div>;
  const c = community.data;
  const post = async () => {
    setBusy(true); setError(null);
    try {
      const t = await communityApi.createThread(c.id, title, body);
      navigate(`/community?t=${t.id}`);
    } catch (e) { setError(err(e, "Could not post")); setBusy(false); }
  };
  return (
    <div className="space-y-6">
      <Link to="/community" className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"><ArrowLeft className="size-4" aria-hidden="true" /> All communities</Link>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="font-mono text-xs text-ink-subtle">{c.kind === "subject" && c.subject ? `${c.subject.code} · ${c.subject.name}` : c.kind === "course" && c.course ? `Course · ${c.course.code}` : "Institution-wide"}</p>
          <h2 className="flex flex-wrap items-center gap-3 font-display text-[2rem] leading-tight font-medium tracking-tight">{c.name} <StatusTag status={c.status} /></h2>
          {c.description && <p className="mt-1 max-w-prose text-sm text-ink-muted">{c.description}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {c.can_post && !composing && <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setComposing(true)}>Start a discussion</Button>}
          {c.can_moderate && c.status === "active" && <Button onClick={async () => { await communityApi.setStatus(c.id, "lock"); community.reload(); }}>Lock</Button>}
          {c.can_moderate && c.status === "locked" && <Button onClick={async () => { await communityApi.setStatus(c.id, "unlock"); community.reload(); }}>Unlock</Button>}
          {c.can_moderate && c.status !== "archived" && <ConfirmButton label="Archive" confirmLabel="Archive" question="Archive? It becomes read-only." onConfirm={async () => { await communityApi.setStatus(c.id, "archive"); community.reload(); }} />}
          {c.can_moderate && c.status === "archived" && <Button onClick={async () => { await communityApi.setStatus(c.id, "restore"); community.reload(); }}>Restore</Button>}
        </div>
      </header>
      {c.status !== "active" && <p className="rounded-xl bg-sunken px-4 py-3 text-sm text-ink-muted">This community is {c.status}: you can read, but not post.</p>}
      {composing && (
        <form onSubmit={(e) => { e.preventDefault(); void post(); }} className="oc-reveal space-y-3 rounded-2xl bg-surface px-5 py-5 shadow-e1 ring-1 ring-line" aria-label="New discussion">
          <TextInput id="th-title" label="Title" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
          <TextArea id="th-body" label="Your question or idea" required rows={5} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)} />
          <FormError message={error} />
          <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy}>Post</Button><Button variant="ghost" onClick={() => setComposing(false)}>Cancel</Button></div>
        </form>
      )}
      {threads.status === "loading" && <div className="oc-panel"><Loading label="Loading discussions…" /></div>}
      {threads.status === "error" && <div className="oc-panel"><LoadError error={threads.error} onRetry={threads.reload} /></div>}
      {threads.status === "ready" && threads.data.length === 0 && <div className="oc-panel"><Empty title="No discussions yet">{c.can_post ? "Ask the first question." : ""}</Empty></div>}
      {threads.status === "ready" && threads.data.length > 0 && (
        <ol className="oc-panel">
          {threads.data.map((t: Thread) => (
            <li key={t.id} className="border-b border-line last:border-b-0">
              <Link to={`/community?t=${t.id}`} className="oc-reveal grid gap-1 px-5 py-4 transition-colors hover:bg-sunken/60 sm:grid-cols-[minmax(0,1fr)_6rem] sm:items-center sm:px-6">
                <span className="min-w-0">
                  <span className="flex items-center gap-2">
                    {t.pinned && <Pin className="size-3.5 shrink-0 text-accent" aria-label="Pinned" />}
                    {t.locked && <Lock className="size-3.5 shrink-0 text-pending" aria-label="Locked" />}
                    <span className={`truncate font-medium ${t.removed ? "text-ink-subtle italic" : ""}`}>{t.removed ? "Removed discussion" : t.title}</span>
                  </span>
                  <Byline a={t.author} at={t.created_at} />
                </span>
                <span className="text-right font-mono text-xs text-ink-subtle"><span className="font-display text-xl text-ink not-italic">{t.reply_count}</span> {t.reply_count === 1 ? "reply" : "replies"}</span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

// ---- Thread --------------------------------------------------------------------------------

function ReplyRow({ r, canModerate, open, onChanged }: { r: Reply; canModerate: boolean; open: boolean; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.body ?? "");
  const [error, setError] = useState<string | null>(null);
  return (
    <li className="border-b border-line px-5 py-4 last:border-b-0 sm:px-6">
      <Byline a={r.author} at={r.created_at} edited={r.edited_at} />
      {r.removed ? (
        <p className="mt-1 text-sm text-ink-subtle italic">{r.removed_by_moderator ? "Removed by a moderator." : "Removed by its author."}</p>
      ) : editing ? (
        <form onSubmit={async (e) => { e.preventDefault(); try { await communityApi.editReply(r.id, text); setEditing(false); onChanged(); } catch (x) { setError(err(x, "Could not save")); } }} className="mt-2 space-y-2">
          <TextArea id={`edit-${r.id}`} label="Edit reply" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          <FormError message={error} />
          <div className="flex gap-2"><Button type="submit" variant="primary" className="h-8">Save</Button><Button variant="ghost" className="h-8" onClick={() => setEditing(false)}>Cancel</Button></div>
        </form>
      ) : (
        <p className="mt-1 text-[0.9375rem] leading-relaxed whitespace-pre-wrap">{r.body}</p>
      )}
      {!r.removed && !editing && (r.is_author || canModerate) && (
        <p className="mt-2 flex gap-3 text-xs">
          {r.is_author && open && <button type="button" className="font-medium text-accent hover:underline" onClick={() => setEditing(true)}>Edit</button>}
          <button type="button" className="font-medium text-danger hover:underline" onClick={async () => { if (window.confirm("Remove this reply? It will show as removed.")) { await communityApi.removeReply(r.id); onChanged(); } }}>Remove</button>
        </p>
      )}
    </li>
  );
}

function ThreadView({ id }: { id: string }) {
  const data = useApi((s) => communityApi.thread(id, s), [id]);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (data.status === "loading") return <div className="oc-panel"><Loading label="Loading discussion…" /></div>;
  if (data.status === "error") return <div className="oc-panel"><LoadError error={data.error} onRetry={data.reload} /></div>;
  const t = data.data;
  const mod = async (action: Parameters<typeof communityApi.moderate>[1]) => { await communityApi.moderate(t.id, action); data.reload(); };
  return (
    <article className="space-y-6">
      <Link to={`/community?c=${t.community.id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"><ArrowLeft className="size-4" aria-hidden="true" /> {t.community.name}</Link>
      <header className="border-l-4 border-accent pl-5">
        <h2 className={`font-display text-[2rem] leading-tight font-medium tracking-tight ${t.removed ? "text-ink-subtle italic" : ""}`}>{t.removed ? "Removed discussion" : t.title}</h2>
        <div className="mt-1 flex flex-wrap items-center gap-2"><Byline a={t.author} at={t.created_at} edited={t.edited_at} />{t.pinned && <span className="text-xs font-semibold text-accent">Pinned</span>}{t.locked && <span className="text-xs font-semibold text-pending">Locked</span>}{t.archived && <span className="text-xs font-semibold text-ink-subtle">Archived</span>}</div>
      </header>
      {!t.removed && <p className="max-w-prose text-[1.0625rem] leading-relaxed whitespace-pre-wrap">{t.body}</p>}
      {(t.can_moderate || t.is_author) && !t.removed && (
        <div className="flex flex-wrap gap-2" aria-label="Discussion actions">
          {t.can_moderate && <Button className="h-8" onClick={() => mod(t.pinned ? "unpin" : "pin")}>{t.pinned ? "Unpin" : "Pin"}</Button>}
          {t.can_moderate && <Button className="h-8" onClick={() => mod(t.locked ? "unlock" : "lock")}>{t.locked ? "Unlock" : "Lock"}</Button>}
          {t.can_moderate && <Button className="h-8" onClick={() => mod(t.archived ? "unarchive" : "archive")}>{t.archived ? "Unarchive" : "Archive"}</Button>}
          <ConfirmButton label="Remove" confirmLabel="Remove" question="Remove this discussion? Replies stay on record." onConfirm={async () => { await communityApi.removeThread(t.id); data.reload(); }} />
        </div>
      )}
      <section aria-labelledby="replies-title">
        <h3 id="replies-title" className="mb-3 font-display text-xl font-medium">{t.reply_count} {t.reply_count === 1 ? "reply" : "replies"}</h3>
        {t.replies.length > 0 && <ol className="oc-panel">{t.replies.map((r) => <ReplyRow key={r.id} r={r} canModerate={t.can_moderate} open={t.can_reply} onChanged={data.reload} />)}</ol>}
        {t.can_reply ? (
          <form onSubmit={async (e) => { e.preventDefault(); setBusy(true); setError(null); try { await communityApi.reply(t.id, text); setText(""); data.reload(); } catch (x) { setError(err(x, "Could not reply")); } finally { setBusy(false); } }} className="mt-4 space-y-2" aria-label="Reply">
            <TextArea id="reply-body" label="Your reply" required rows={3} maxLength={10000} value={text} onChange={(e) => setText(e.target.value)} />
            <FormError message={error} />
            <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}>Reply</Button>
          </form>
        ) : (
          <p className="mt-4 rounded-xl bg-sunken px-4 py-3 text-sm text-ink-muted">Replies are closed for this discussion.</p>
        )}
      </section>
    </article>
  );
}

/** Communities: discussions tied to the institution, courses and subjects. */
export function CommunityPage({ institution }: { institution: ActiveInstitution }) {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const c = params.get("c");
  const t = params.get("t");
  return (
    <div className="space-y-6">
      {!c && !t && (
        <header className="flex items-start gap-4">
          <MessagesSquare className="mt-1 size-7 shrink-0 text-subject-teal" aria-hidden="true" />
          <div>
            <p className="oc-eyebrow">{institution.name}</p>
            <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Communities</h1>
          </div>
        </header>
      )}
      {t ? <ThreadView key={t} id={t} /> : c ? <Feed key={c} id={c} /> : <Directory institution={institution} />}
    </div>
  );
}
