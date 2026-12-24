import { Link, useLocation } from "react-router";
import { useIsAdmin } from "../features/account";
import { useSettings, useUpdateSettings } from "../features/settings";
import { browserTimeZone } from "../shared/lib/orgDate";
import { Icon } from "../shared/ui/Icon";
import { useActionToast } from "../shared/ui/Toast";

/**
 * Shown to an admin, who alone may set it, on Home until the settings are saved once: dates follow UTC
 * until the org's time zone is set. One click sets the browser's zone, or keeps the one set: either way the banner
 * goes. One thin line, on Home only, so it does not stand above the work of every page.
 */
export function TimeZoneBanner() {
  const admin = useIsAdmin();
  const { data: settings } = useSettings();
  const update = useUpdateSettings();
  const { toast, fail } = useActionToast();
  const { pathname } = useLocation();
  if (!admin || !settings || settings.confirmed || pathname !== "/") return null;
  const zone = browserTimeZone();
  const current = settings.timezone;

  async function confirm(timezone: string) {
    if (!settings) return;
    try {
      await update.mutateAsync({ version: settings.version, data: { timezone } });
      toast(`Time zone set to ${timezone}`);
    } catch (err) {
      fail(err);
    }
  }

  return (
    <div
      role="status"
      className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-info/30 bg-info-soft px-3 py-1.5 text-[13px]"
    >
      <Icon name="alert" className="size-4 text-info" />
      <p className="min-w-0 grow basis-64 text-fg-2">
        Dates follow <span className="font-medium text-fg">{current}</span>: "today" changes at midnight there. Set the
        time zone here or in{" "}
        <Link to="/settings" className="text-primary underline-offset-2 hover:underline">
          Settings
        </Link>
        .
      </p>
      <button
        type="button"
        className="btn btn-sm btn-primary"
        disabled={update.isPending}
        onClick={() => void confirm(zone)}
      >
        {zone === current ? `Keep ${zone}` : `Use ${zone}`}
      </button>
      {zone !== current && (
        <button type="button" className="btn btn-sm" disabled={update.isPending} onClick={() => void confirm(current)}>
          Keep {current}
        </button>
      )}
    </div>
  );
}
