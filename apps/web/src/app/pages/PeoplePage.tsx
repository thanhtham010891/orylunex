import { PeopleList } from "../../features/account";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader } from "../../shared/ui/Feedback";
import { AdminOnly } from "../AdminOnly";
import { SettingsTabs } from "../SettingsTabs";

/** Settings → People: who can sign in, for an admin. */
export function PeoplePage() {
  useDocumentTitle("People");
  return (
    <>
      <PageHeader title="Settings" subtitle="For everyone in your organization." />
      <SettingsTabs />
      <AdminOnly>
        <PeopleList />
      </AdminOnly>
    </>
  );
}
