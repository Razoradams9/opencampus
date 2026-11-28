import { Loader2, MailCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { AuthLayout } from "../components/auth/AuthLayout";
import { Field, FormError, SubmitButton } from "../components/auth/FormControls";
import { ApiError, apiRequest } from "../lib/api";
import type { InvitationLookup } from "../lib/admin/api";
import { useAuth } from "../lib/auth/AuthContext";
import { authRequest } from "../lib/auth/session";
import type { Me } from "../lib/auth/types";
import { ROLE_LABEL } from "../lib/auth/types";
import { Link, navigate } from "../lib/router";

const STASH = "oc_invite_token";

/** Token from the URL fragment (never sent to servers), or from before a sign-in redirect. */
function readToken(): string | null {
  const fromHash = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (fromHash) return fromHash;
  try {
    return sessionStorage.getItem(STASH);
  } catch {
    return null;
  }
}

function stash(token: string | null) {
  try {
    if (token) sessionStorage.setItem(STASH, token);
    else sessionStorage.removeItem(STASH);
  } catch {
    /* storage unavailable: the user can reopen the link */
  }
}

export function InvitePage() {
  const { status, me, registerWithInvitation, switchInstitution, logout } = useAuth();
  const [token] = useState(readToken);
  const [info, setInfo] = useState<InvitationLookup | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    if (!token) return;
    apiRequest<InvitationLookup>("/api/invitations/lookup", { method: "POST", body: { token } }).then(setInfo, (e) =>
      setLoadError(e instanceof ApiError ? e.message : "Could not check the invitation"),
    );
  }, [token]);

  const done = () => {
    stash(null);
    navigate("/", { replace: true });
  };

  const acceptSignedIn = async () => {
    setError(null);
    setBusy(true);
    try {
      const updated = await authRequest<Me>("/api/invitations/accept", { method: "POST", body: { token } });
      if (updated.active_institution) await switchInstitution(updated.active_institution.id);
      done();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not accept the invitation");
      setBusy(false);
    }
  };

  const createAccount = async () => {
    setError(null);
    setBusy(true);
    try {
      await registerWithInvitation(token!, name, password);
      done();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create your account");
      setBusy(false);
    }
  };

  let body;
  if (!token) body = <p className="text-sm text-ink-muted">This page needs the full invitation link from your email.</p>;
  else if (loadError) body = <FormError message={loadError} />;
  else if (!info || status === "loading") body = <p className="flex items-center gap-2 text-sm text-ink-subtle"><Loader2 className="size-4 animate-spin" aria-hidden="true" /> Checking your invitation…</p>;
  else if (info.status !== "pending")
    body = <p className="text-sm text-ink-muted">This invitation has {info.status === "accepted" ? "already been used" : info.status === "expired" ? "expired" : "been withdrawn"}. Ask {info.institution_name} for a new one.</p>;
  else if (status === "authenticated" && me) {
    body =
      me.user.email === info.email ? (
        <div className="space-y-4">
          <FormError message={error} />
          <button type="button" onClick={() => void acceptSignedIn()} disabled={busy} className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 text-sm font-semibold text-white shadow-e2 hover:brightness-110 disabled:opacity-70">
            {busy && <Loader2 className="size-4 animate-spin" aria-hidden="true" />} Join {info.institution_name}
          </button>
        </div>
      ) : (
        <div className="space-y-3 text-sm text-ink-muted">
          <p>You are signed in as <strong className="text-ink">{me.user.email}</strong>, but this invitation is for <strong className="text-ink">{info.email}</strong>.</p>
          <button type="button" onClick={() => { stash(token); void logout(); }} className="font-medium text-accent hover:underline">Sign out and use the invited account</button>
        </div>
      );
  } else if (info.account_exists) {
    body = (
      <div className="space-y-3 text-sm text-ink-muted">
        <p>An account for <strong className="text-ink">{info.email}</strong> already exists. Sign in, then you'll come back here to accept.</p>
        <Link to="/login?next=%2Finvite" onClick={() => stash(token)} className="inline-flex h-11 w-full items-center justify-center rounded-xl bg-accent px-4 text-sm font-semibold text-white shadow-e2 hover:brightness-110">Sign in to accept</Link>
      </div>
    );
  } else {
    body = (
      <form onSubmit={(e) => { e.preventDefault(); void createAccount(); }} className="space-y-4">
        <Field id="inv-email" label="Email" value={info.email} disabled readOnly />
        <Field id="inv-name" label="Full name" required autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        <Field id="inv-password" label="Password" type="password" required minLength={12} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} hint="At least 12 characters." />
        <FormError message={error} />
        <SubmitButton busy={busy}>Create account and join</SubmitButton>
      </form>
    );
  }

  return (
    <AuthLayout
      eyebrow="Invitation"
      title={info ? `Join ${info.institution_name}` : "Your invitation"}
      intro={
        info ? (
          <p className="flex items-center gap-2"><MailCheck className="size-4 text-accent" aria-hidden="true" /> As {ROLE_LABEL[info.role].toLowerCase()}, for {info.email}.</p>
        ) : null
      }
      footer={<Link to="/" className="font-medium text-accent hover:underline">Go to OpenCampus</Link>}
    >
      {body}
    </AuthLayout>
  );
}
