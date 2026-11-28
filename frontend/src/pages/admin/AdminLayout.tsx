import { ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Empty } from "../../components/ui/DataState";
import type { ActiveInstitution } from "../../lib/auth/types";
import { Link } from "../../lib/router";

export interface AdminSection {
  to: string;
  label: string;
}

/** Sections of the administration area; added module by module. */
export const ADMIN_SECTIONS: AdminSection[] = [
  { to: "/admin", label: "Overview" },
  { to: "/admin/members", label: "Members" },
  { to: "/admin/courses", label: "Courses & Subjects" },
  { to: "/admin/enrolments", label: "Enrolments" },
  { to: "/admin/faculty", label: "Faculty Assignments" },
  { to: "/admin/timetable", label: "Timetable" },
  { to: "/admin/settings", label: "Settings" },
];

/**
 * Frame for /admin/*: an editorial header and a second-level tab row, so the
 * main sidebar keeps a single "Administration" entry.
 */
export function AdminLayout({ institution, pathname, children }: { institution: ActiveInstitution; pathname: string; children: ReactNode }) {
  if (institution.role !== "college_admin") {
    return (
      <div className="oc-panel">
        <Empty title="Administrators only">Administration is available to your institution's college administrators.</Empty>
      </div>
    );
  }
  return (
    <div className="space-y-6">
      <header className="flex items-start gap-4">
        <ShieldCheck className="mt-1 size-7 shrink-0 text-accent" aria-hidden="true" />
        <div className="min-w-0">
          <p className="oc-eyebrow">Administration</p>
          <h1 className="font-display text-[2.25rem] leading-none font-medium tracking-tight sm:text-[2.75rem]">{institution.name}</h1>
        </div>
      </header>
      <nav aria-label="Administration" className="-mx-4 border-b border-line px-4 sm:mx-0 sm:px-0">
        <ul className="oc-scroll-x flex gap-1">
          {ADMIN_SECTIONS.map((s) => {
            const current = pathname === s.to;
            return (
              <li key={s.to} className="shrink-0">
                <Link
                  to={s.to}
                  aria-current={current ? "page" : undefined}
                  className={`relative block px-3 py-2.5 text-sm font-medium transition-colors duration-150 ${current ? "text-accent" : "text-ink-muted hover:text-ink"}`}
                >
                  {s.label}
                  {current && <span className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-accent" aria-hidden="true" />}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      {children}
    </div>
  );
}
