import { NotFound } from "../../components/StatusScreens";
import type { ActiveInstitution } from "../../lib/auth/types";
import { AdminLayout } from "./AdminLayout";
import { AdminOverview } from "./AdminOverview";
import { AdminSettings } from "./AdminSettings";

/** /admin/* router. The backend authorises every call; this only picks a view. */
export function AdminPage({ institution, pathname }: { institution: ActiveInstitution; pathname: string }) {
  let view;
  if (pathname === "/admin") view = <AdminOverview />;
  else if (pathname === "/admin/settings") view = <AdminSettings />;
  else view = <NotFound />;
  return (
    <AdminLayout institution={institution} pathname={pathname}>
      {view}
    </AdminLayout>
  );
}
