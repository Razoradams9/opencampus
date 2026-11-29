import { Bell, Check } from "lucide-react";
import { useEffect, useState } from "react";
import { Empty, LoadError, Loading } from "../components/ui/DataState";
import { SectionHeading } from "../components/ui/SectionHeading";
import { ApiError } from "../lib/api";
import type { ActiveInstitution } from "../lib/auth/types";
import {
  ago,
  announceChange,
  hrefFor,
  KIND_LABEL,
  notificationsApi,
  type AppNotification,
  type PreferenceKey,
  type Preferences,
} from "../lib/notifications/api";
import { navigate } from "../lib/router";
import { useApi } from "../lib/useApi";

const PAGE = 30;

const SWITCHES: { key: PreferenceKey; label: string; hint: string }[] = [
  { key: "announcements", label: "Announcements", hint: "Published notices addressed to you." },
  { key: "assignments", label: "Assignments", hint: "New assignments, submissions received and grades." },
  { key: "assignment_reminders", label: "Deadline reminders", hint: "A day before an assignment you haven't submitted is due." },
  { key: "timetable", label: "Timetable changes", hint: "Moved or cancelled classes." },
  { key: "community", label: "Community activity", hint: "New faculty threads and replies in your discussions." },
];

function Inbox() {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [extra, setExtra] = useState<AppNotification[]>([]);
  const [more, setMore] = useState<"idle" | "busy" | "done">("idle");
  const [readIds, setReadIds] = useState<Set<string>>(new Set());
  const [allRead, setAllRead] = useState(false);
  const list = useApi((s) => notificationsApi.list({ unreadOnly, limit: PAGE }, s), [unreadOnly]);
  const { reload } = list;
  useEffect(() => {
    setExtra([]);
    setMore("idle");
    setReadIds(new Set());
    setAllRead(false);
  }, [unreadOnly, list.data]);

  const items = [...(list.data ?? []), ...extra].map((n) => (allRead || readIds.has(n.id) ? { ...n, read: true } : n));
  const loadMore = async () => {
    setMore("busy");
    try {
      const next = await notificationsApi.list({ unreadOnly, limit: PAGE, offset: items.length });
      setExtra((e) => [...e, ...next]);
      setMore(next.length < PAGE ? "done" : "idle");
    } catch {
      setMore("idle");
    }
  };
  const open = (n: AppNotification) => {
    if (!n.read) {
      setReadIds((ids) => new Set(ids).add(n.id));
      notificationsApi.markRead(n.id).then(announceChange, () => undefined);
    }
    const href = hrefFor(n);
    if (href) navigate(href);
  };
  const readAll = () => {
    setAllRead(true);
    notificationsApi.markAll().then(announceChange, () => setAllRead(false));
  };

  return (
    <section aria-labelledby="inbox-h">
      <SectionHeading
        id="inbox-h"
        title="Inbox"
        accent="var(--oc-accent)"
        meta={
          <span className="flex items-center gap-3">
            <label className="flex cursor-pointer items-center gap-1.5 font-sans text-sm">
              <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} className="accent-(--oc-accent)" /> Unread only
            </label>
            <button type="button" onClick={readAll} className="flex items-center gap-1 rounded-oc px-2 py-1 font-sans text-sm font-medium text-accent hover:bg-sunken">
              <Check className="size-3.5" aria-hidden="true" /> Mark all read
            </button>
          </span>
        }
      />
      <div className="overflow-hidden rounded-2xl bg-surface shadow-e1 ring-1 ring-line">
        {list.status === "loading" ? (
          <Loading label="Loading notifications…" />
        ) : list.error ? (
          <LoadError error={list.error} onRetry={reload} />
        ) : items.length === 0 ? (
          <Empty title={unreadOnly ? "Nothing unread" : "No notifications yet"}>
            You'll hear about announcements, coursework, timetable changes and discussions you take part in.
          </Empty>
        ) : (
          <ul className="divide-y divide-line">
            {items.map((n) => (
              <li key={n.id}>
                <button type="button" onClick={() => open(n)} className="grid w-full grid-cols-[auto_1fr_auto] items-baseline gap-x-4 px-5 py-4 text-left hover:bg-sunken/50 sm:px-6">
                  <span className={`size-2 translate-y-[-1px] rounded-full ${n.read ? "bg-line-strong/40" : "bg-accent"}`} aria-hidden="true" />
                  <span className="min-w-0">
                    <span className="block font-mono text-[0.6875rem] tracking-wide text-ink-subtle uppercase">{KIND_LABEL[n.kind]}</span>
                    <span className={`mt-0.5 block ${n.read ? "text-ink-muted" : "font-semibold text-ink"}`}>{n.title}</span>
                    <span className="mt-0.5 block text-sm break-words text-ink-muted">{n.message}</span>
                    {!n.read && <span className="sr-only">Unread.</span>}
                  </span>
                  <time dateTime={n.created_at} title={new Date(n.created_at).toLocaleString()} className="font-mono text-xs text-ink-subtle">
                    {ago(n.created_at)}
                  </time>
                </button>
              </li>
            ))}
          </ul>
        )}
        {items.length >= PAGE && more !== "done" && (
          <button type="button" disabled={more === "busy"} onClick={() => void loadMore()} className="block w-full border-t border-line px-5 py-3 text-sm font-medium text-accent hover:bg-sunken/50 disabled:opacity-60">
            {more === "busy" ? "Loading…" : "Show older"}
          </button>
        )}
      </div>
    </section>
  );
}

function PreferencesPanel() {
  const prefs = useApi((s) => notificationsApi.preferences(s), []);
  const [local, setLocal] = useState<Preferences | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = local ?? prefs.data;

  const toggle = async (key: PreferenceKey, value: boolean) => {
    if (!current) return;
    const before = current;
    setLocal({ ...current, [key]: value });
    setError(null);
    try {
      setLocal(await notificationsApi.savePreferences({ [key]: value }));
    } catch (e) {
      setLocal(before);
      setError(e instanceof ApiError ? e.message : "Could not save the preference");
    }
  };

  return (
    <section aria-labelledby="prefs-h">
      <SectionHeading id="prefs-h" title="Preferences" accent="var(--oc-subject-teal)" />
      <div className="rounded-2xl bg-surface shadow-e1 ring-1 ring-line">
        {prefs.status === "loading" && !current ? (
          <Loading label="Loading preferences…" />
        ) : prefs.error && !current ? (
          <LoadError error={prefs.error} onRetry={prefs.reload} />
        ) : current ? (
          <ul className="divide-y divide-line">
            {SWITCHES.map((s) => (
              <li key={s.key} className="flex items-start justify-between gap-4 px-5 py-3.5 sm:px-6">
                <label htmlFor={`pref-${s.key}`} className="min-w-0 cursor-pointer">
                  <span className="block text-sm font-medium">{s.label}</span>
                  <span className="block text-xs text-ink-subtle">{s.hint}</span>
                </label>
                <input
                  id={`pref-${s.key}`}
                  type="checkbox"
                  role="switch"
                  aria-checked={current[s.key]}
                  checked={current[s.key]}
                  onChange={(e) => void toggle(s.key, e.target.checked)}
                  className="oc-switch mt-0.5 shrink-0"
                />
              </li>
            ))}
            <li className="px-5 py-3.5 text-xs text-ink-subtle sm:px-6">
              Account notices (role or membership changes) are always delivered.
            </li>
          </ul>
        ) : null}
        {error && <p role="alert" className="border-t border-line px-5 py-3 text-sm text-danger sm:px-6">{error}</p>}
      </div>
    </section>
  );
}

export function NotificationsPage({ institution }: { institution: ActiveInstitution }) {
  return (
    <div className="space-y-8">
      <header className="flex items-start gap-4">
        <Bell className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
        <div>
          <p className="oc-eyebrow">{institution.name}</p>
          <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">Notifications</h1>
        </div>
      </header>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Inbox />
        <PreferencesPanel />
      </div>
    </div>
  );
}
