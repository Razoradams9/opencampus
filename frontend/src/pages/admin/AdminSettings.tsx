import { CircleCheck } from "lucide-react";
import { useState } from "react";
import { FormError } from "../../components/auth/FormControls";
import { LoadError, Loading } from "../../components/ui/DataState";
import { Button, TextArea, TextInput } from "../../components/ui/Form";
import { ApiError } from "../../lib/api";
import { adminApi, type InstitutionSettings, type SettingsInput } from "../../lib/admin/api";
import { formatDateTime } from "../../lib/academic/deadlines";
import { useApi } from "../../lib/useApi";

type FormState = Record<keyof SettingsInput, string>;
const FIELDS: (keyof SettingsInput)[] = ["name", "description", "contact_email", "contact_phone", "website_url", "address", "current_academic_year", "current_academic_period"];

function toForm(s: InstitutionSettings): FormState {
  return Object.fromEntries(FIELDS.map((k) => [k, s[k] ?? ""])) as FormState;
}

function SettingsForm({ loaded }: { loaded: InstitutionSettings }) {
  // The last saved state is the baseline for "what changed".
  const [initial, setInitial] = useState(loaded);
  const [form, setForm] = useState<FormState>(toForm(loaded));
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof SettingsInput, v: string) => {
    setSaved(false);
    setForm((f) => ({ ...f, [k]: v }));
  };

  const save = async () => {
    setError(null);
    setBusy(true);
    // Send only changed fields; blank optional fields are cleared (null).
    const original = toForm(initial);
    const body: SettingsInput = {};
    for (const k of FIELDS) if (form[k] !== original[k]) (body as Record<string, string | null>)[k] = k === "name" ? form[k] : form[k].trim() || null;
    try {
      const next = await adminApi.updateSettings(body);
      setInitial(next);
      setForm(toForm(next));
      setSaved(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save settings");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="space-y-8">
        <fieldset className="oc-panel space-y-4 px-5 py-5 sm:px-6">
          <legend className="sr-only">Profile</legend>
          <p className="oc-eyebrow">Profile</p>
          <TextInput id="set-name" label="Institution name" required maxLength={200} value={form.name} onChange={(e) => set("name", e.target.value)} />
          <TextArea id="set-desc" label="Description" rows={4} maxLength={4000} value={form.description} onChange={(e) => set("description", e.target.value)} />
        </fieldset>
        <fieldset className="oc-panel space-y-4 px-5 py-5 sm:px-6">
          <legend className="sr-only">Contact</legend>
          <p className="oc-eyebrow">Contact</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <TextInput id="set-email" label="Contact email" type="email" value={form.contact_email} onChange={(e) => set("contact_email", e.target.value)} />
            <TextInput id="set-phone" label="Phone" type="tel" value={form.contact_phone} onChange={(e) => set("contact_phone", e.target.value)} />
          </div>
          <TextInput id="set-web" label="Website" type="url" placeholder="https://" value={form.website_url} onChange={(e) => set("website_url", e.target.value)} />
          <TextArea id="set-address" label="Address" rows={3} maxLength={1000} value={form.address} onChange={(e) => set("address", e.target.value)} />
        </fieldset>
        <fieldset className="oc-panel space-y-4 px-5 py-5 sm:px-6">
          <legend className="sr-only">Academic defaults</legend>
          <p className="oc-eyebrow">Academic defaults</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <TextInput id="set-year" label="Current academic year" placeholder="2026-27" value={form.current_academic_year} onChange={(e) => set("current_academic_year", e.target.value)} hint="Form 2026-27. Used as the default in enrolment and teaching forms." />
            <TextInput id="set-period" label="Current period" placeholder="Semester 1" maxLength={40} value={form.current_academic_period} onChange={(e) => set("current_academic_period", e.target.value)} />
          </div>
        </fieldset>
        <div className="space-y-3">
          <FormError message={error} />
          {saved && <p role="status" className="flex items-center gap-2 text-sm font-medium text-success"><CircleCheck className="size-4" aria-hidden="true" /> Settings saved.</p>}
          <Button type="submit" variant="primary" busy={busy}>Save settings</Button>
        </div>
      </div>
      <aside className="space-y-3 text-sm">
        <div className="oc-panel px-5 py-4">
          <p className="oc-eyebrow mb-2">Managed by the platform</p>
          <dl className="space-y-1.5">
            <div className="flex justify-between gap-2"><dt className="text-ink-subtle">Code</dt><dd className="font-mono">{initial.slug}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-ink-subtle">Status</dt><dd className="capitalize">{initial.status}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-ink-subtle">Time zone</dt><dd>{initial.timezone}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-ink-subtle">Open sign-up</dt><dd>{initial.allow_self_registration ? "On" : "Off"}</dd></div>
          </dl>
          <p className="mt-3 text-xs text-ink-subtle">Contact your platform operator to change these.</p>
        </div>
        <p className="px-1 font-mono text-[0.6875rem] text-ink-subtle">Last updated {formatDateTime(initial.updated_at)}</p>
      </aside>
    </form>
  );
}

export function AdminSettings() {
  const settings = useApi((signal) => adminApi.settings(signal), []);
  if (settings.status === "loading") return <div className="oc-panel"><Loading label="Loading settings…" /></div>;
  if (settings.status === "error") return <div className="oc-panel"><LoadError error={settings.error} onRetry={settings.reload} /></div>;
  return <SettingsForm loaded={settings.data} />;
}
