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
