import { NotFound } from "../../components/StatusScreens";
import type { ActiveInstitution } from "../../lib/auth/types";
import { AdminCourses } from "./AdminCourses";
import { AdminEnrolments } from "./AdminEnrolments";
import { AdminFaculty } from "./AdminFaculty";
import { AdminLayout } from "./AdminLayout";
import { AdminTimetable } from "./AdminTimetable";
import { AdminMembers } from "./AdminMembers";
import { AdminOverview } from "./AdminOverview";
import { AdminSettings } from "./AdminSettings";

/** /admin/* router. The backend authorises every call; this only picks a view. */
export function AdminPage({ institution, pathname }: { institution: ActiveInstitution; pathname: string }) {
  let view;
  if (pathname === "/admin") view = <AdminOverview />;
  else if (pathname === "/admin/settings") view = <AdminSettings />;
  else if (pathname === "/admin/members") view = <AdminMembers />;
  else if (pathname === "/admin/courses") view = <AdminCourses />;
  else if (pathname === "/admin/enrolments") view = <AdminEnrolments />;
  else if (pathname === "/admin/faculty") view = <AdminFaculty />;
  else if (pathname === "/admin/timetable") view = <AdminTimetable />;
  else view = <NotFound />;
  return (
    <AdminLayout institution={institution} pathname={pathname}>
      {view}
    </AdminLayout>
  );
}
