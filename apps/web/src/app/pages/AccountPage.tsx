import { AccountPanel } from "../../features/account";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader } from "../../shared/ui/Feedback";
import { SettingsTabs } from "../SettingsTabs";

/** Settings → Account: the signed-in person's own. */
export function AccountPage() {
  useDocumentTitle("Account");
  return (
    <>
      <PageHeader title="Settings" subtitle="Your account, for you only." />
      <SettingsTabs />
      <AccountPanel />
    </>
  );
}
