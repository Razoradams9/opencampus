import { Bell } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ago, announceChange, hrefFor, KIND_LABEL, NOTIFICATIONS_CHANGED, notificationsApi, type AppNotification } from "../lib/notifications/api";
import { Link, navigate } from "../lib/router";

const POLL_MS = 60_000;

/**
 * Unread dot plus a short panel of recent notifications. Polls the unread
 * count once a minute (and when the tab regains focus); the list itself is
 * fetched only when the panel opens.
 */
export function NotificationsMenu({ enabled }: { enabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const [failed, setFailed] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  const refreshCount = useCallback(() => {
    if (!enabled) return;
    notificationsApi.unread().then((r) => setUnread(r.unread), () => undefined);
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    refreshCount();
    const timer = window.setInterval(() => document.visibilityState === "visible" && refreshCount(), POLL_MS);
    const onFocus = () => refreshCount();
    window.addEventListener("focus", onFocus);
    window.addEventListener(NOTIFICATIONS_CHANGED, onFocus);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener(NOTIFICATIONS_CHANGED, onFocus);
    };
  }, [enabled, refreshCount]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setFailed(false);
    notificationsApi.list({ limit: 8 }, controller.signal).then(setItems, (e) => e?.name !== "AbortError" && setFailed(true));
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      controller.abort();
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const openItem = async (n: AppNotification) => {
    setOpen(false);
    if (!n.read) {
      setItems((list) => list?.map((x) => (x.id === n.id ? { ...x, read: true } : x)) ?? null);
      setUnread((u) => Math.max(0, u - 1));
      notificationsApi.markRead(n.id).then(announceChange, () => undefined);
    }
    const href = hrefFor(n);
    if (href) navigate(href);
  };

  const readAll = async () => {
    setItems((list) => list?.map((x) => ({ ...x, read: true })) ?? null);
    setUnread(0);
    notificationsApi.markAll().then(announceChange, () => refreshCount());
  };

  if (!enabled) return null;
  return (
    <div ref={rootRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        title="Notifications"
        className={`relative grid size-9 place-items-center rounded-oc text-ink-muted transition-colors hover:bg-sunken hover:text-ink ${open ? "bg-sunken text-ink" : ""}`}
      >
        <Bell className="size-[1.125rem]" aria-hidden="true" />
        {/* A calm dot, not a counter: the panel shows what's there. */}
        {unread > 0 && <span className="absolute top-2 right-2 size-2 rounded-full bg-accent ring-2 ring-canvas" aria-hidden="true" />}
      </button>

      {open && (
        <div id={panelId} role="region" aria-label="Notifications" className="absolute right-0 z-30 mt-2 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-card bg-surface shadow-e3">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <p className="oc-eyebrow">Notifications</p>
            {unread > 0 && (
              <button type="button" onClick={readAll} className="text-[0.75rem] font-medium text-accent hover:underline">
                Mark all read
              </button>
            )}
          </div>
          {failed ? (
            <p role="alert" className="px-4 py-4 text-sm text-ink-subtle">Couldn't load notifications.</p>
          ) : items === null ? (
            <p role="status" className="px-4 py-4 text-sm text-ink-subtle">Loading…</p>
          ) : items.length === 0 ? (
            <p className="px-4 py-4 text-sm text-ink-subtle">You're all caught up.</p>
          ) : (
            <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto">
              {items.map((n) => (
                <li key={n.id}>
                  <button type="button" onClick={() => void openItem(n)} className="flex w-full gap-3 px-4 py-3 text-left hover:bg-sunken/60">
                    <span className={`mt-1.5 size-1.5 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-accent"}`} aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm ${n.read ? "text-ink-muted" : "font-medium text-ink"}`}>{n.title}</span>
                      <span className="mt-0.5 block truncate text-xs text-ink-subtle">{n.message}</span>
                      <span className="mt-1 block font-mono text-[0.6875rem] text-ink-subtle">
                        {KIND_LABEL[n.kind]} · {ago(n.created_at)}
                        {!n.read && <span className="sr-only"> · unread</span>}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Link to="/notifications" onClick={() => setOpen(false)} className="block border-t border-line bg-canvas/60 px-4 py-2.5 text-[0.75rem] font-medium text-accent hover:underline">
            All notifications and preferences
          </Link>
        </div>
      )}
    </div>
  );
}
