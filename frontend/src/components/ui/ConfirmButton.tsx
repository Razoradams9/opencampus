import { useEffect, useRef, useState } from "react";
import { Button } from "./Form";

/**
 * Two-step button for sensitive actions: the first press asks, the second
 * confirms. Escape or "Cancel" backs out; focus moves to the confirm button.
 */
export function ConfirmButton({
  label,
  confirmLabel,
  question,
  onConfirm,
  variant = "danger",
}: {
  label: string;
  confirmLabel: string;
  question: string;
  onConfirm: () => Promise<void>;
  variant?: "danger" | "primary" | "secondary";
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const confirmRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (asking) confirmRef.current?.focus();
  }, [asking]);

  if (!asking) return <Button variant={variant === "danger" ? "secondary" : variant} onClick={() => setAsking(true)}>{label}</Button>;
  return (
    <div role="group" aria-label={question} className="flex flex-wrap items-center gap-2 rounded-xl bg-danger-soft/60 px-3 py-2" onKeyDown={(e) => e.key === "Escape" && setAsking(false)}>
      <span className="text-sm font-medium">{question}</span>
      <button
        ref={confirmRef}
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onConfirm();
          } finally {
            setBusy(false);
            setAsking(false);
          }
        }}
        className={`h-9 rounded-lg px-3 text-sm font-semibold text-white disabled:opacity-60 ${variant === "danger" ? "bg-danger" : "bg-accent"}`}
      >
        {confirmLabel}
      </button>
      <Button variant="ghost" className="h-9" onClick={() => setAsking(false)}>Cancel</Button>
    </div>
  );
}
