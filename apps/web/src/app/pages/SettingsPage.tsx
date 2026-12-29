import { useIsAdmin } from "../../features/account";
import { BackupsCard, SettingsForm, SettingsSummary, useSettings } from "../../features/settings";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { SettingsTabs } from "../SettingsTabs";

export function SettingsPage() {
  useDocumentTitle("Settings");
  const admin = useIsAdmin();
  const { data, isLoading, error } = useSettings();
  return (
    <>
      <PageHeader title="Settings" subtitle="For everyone in your organization." />
      <SettingsTabs />
      {isLoading ? (
        <SkeletonList count={3} />
      ) : blockingError(error, data) || !data ? (
        <QueryError error={error} what="Settings" />
      ) : admin ? (
        <>
          <SettingsForm settings={data} />
          <BackupsCard />
        </>
      ) : (
        <SettingsSummary settings={data} />
      )}
    </>
  );
}
