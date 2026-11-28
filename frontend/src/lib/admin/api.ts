import { authRequest } from "../auth/session";

const base = "/api/admin";

export interface InstitutionSettings {
  id: string;
  slug: string;
  name: string;
  status: "active" | "suspended" | "archived";
  timezone: string;
  allow_self_registration: boolean;
  description: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  website_url: string | null;
  address: string | null;
  current_academic_year: string | null;
  current_academic_period: string | null;
  created_at: string;
  updated_at: string;
}

export type SettingsInput = Partial<Pick<InstitutionSettings, "name" | "description" | "contact_email" | "contact_phone" | "website_url" | "address" | "current_academic_year" | "current_academic_period">>;

export interface Overview {
  institution: InstitutionSettings;
  people: { students: number; faculty: number; admins: number; suspended: number };
  academics: { active_courses: number; active_subjects: number; active_enrolments: number; active_faculty_assignments: number; sessions_this_week: number };
  coursework: { upcoming_assignments: number; pending_submissions: number; submissions_last_7_days: number };
  upcoming_deadlines: { id: string; title: string; subject_code: string; course_code: string; due_at: string; submitted_students: number; enrolled_students: number }[];
  recent_announcements: { id: string; title: string; priority: "normal" | "important" | "urgent"; audience: string; target_code: string | null; published_at: string }[];
  generated_at: string;
}

export const adminApi = {
  overview: (signal?: AbortSignal) => authRequest<Overview>(`${base}/overview`, { signal }),
  settings: (signal?: AbortSignal) => authRequest<InstitutionSettings>(`${base}/institution`, { signal }),
  updateSettings: (body: SettingsInput) => authRequest<InstitutionSettings>(`${base}/institution`, { method: "PATCH", body }),
};

// ---- Members and invitations (M5.2)

export type MemberRole = "student" | "faculty" | "college_admin";
export type MemberStatus = "active" | "suspended";

export interface MemberSummary {
  membership_id: string;
  user_id: string;
  full_name: string;
  email: string;
  role: MemberRole;
  status: MemberStatus;
  joined_at: string;
  last_login_at: string | null;
}

export interface MemberDetail extends MemberSummary {
  is_self: boolean;
  manageable: boolean;
  enrolments: { id: string; course_code: string; course_name: string; academic_year: string; academic_period: string; status: string }[];
  teaching: { id: string; subject_code: string; subject_name: string; course_code: string; academic_year: string; academic_period: string; status: string }[];
  history: { kind: "joined" | "role_changed" | "suspended" | "reactivated"; from_role: MemberRole | null; to_role: MemberRole | null; via: string; actor_name: string | null; created_at: string }[];
}

export interface Invitation {
  id: string;
  email: string;
  role: MemberRole;
  status: "pending" | "accepted" | "revoked" | "expired";
  created_by: string;
  created_at: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
}

export interface InvitationCreated extends Invitation {
  accept_url: string;
  delivery: "smtp" | "dev_file";
}

export interface InvitationLookup {
  institution_name: string;
  institution_slug: string;
  email: string;
  role: MemberRole;
  status: Invitation["status"];
  expires_at: string;
  account_exists: boolean;
}

export const memberApi = {
  list: (params: { q?: string; role?: string; status?: string }, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ limit: "500" });
    for (const [k, v] of Object.entries(params)) if (v) qs.set(k, v);
    return authRequest<MemberSummary[]>(`${base}/members?${qs}`, { signal });
  },
  get: (id: string, signal?: AbortSignal) => authRequest<MemberDetail>(`${base}/members/${encodeURIComponent(id)}`, { signal }),
  change: (id: string, body: { role?: "student" | "faculty"; status?: MemberStatus }) =>
    authRequest<MemberDetail>(`${base}/members/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  invitations: (signal?: AbortSignal) => authRequest<Invitation[]>(`${base}/invitations?limit=200`, { signal }),
  invite: (email: string, role: "student" | "faculty") =>
    authRequest<InvitationCreated>(`${base}/invitations`, { method: "POST", body: { email, role } }),
  revoke: (id: string) => authRequest<Invitation>(`${base}/invitations/${encodeURIComponent(id)}/revoke`, { method: "POST" }),
};
