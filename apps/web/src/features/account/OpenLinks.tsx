import { useState } from "react";
import { formatDateTime } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { blockingError } from "../../shared/api/refresh";
import { QueryError } from "../../shared/ui/Feedback";
import { Section } from "../../shared/ui/Section";
import { useActionToast } from "../../shared/ui/Toast";
import { useOpenLinks, usePeopleMutations } from "./api";
import type { OpenLink } from "./types";

function described(link: OpenLink): string {
  return link.person ? `New password for ${link.person.name}` : "Invite";
}

/** The links not used yet, each with a button that withdraws it, once confirmed. Nothing while there is none. */
export function OpenLinks() {
  const { data: links, error } = useOpenLinks();
  const { withdraw } = usePeopleMutations();
  const { run } = useActionToast();
  const [withdrawing, setWithdrawing] = useState<OpenLink | null>(null);
  if (blockingError(error, links)) return <QueryError error={error} what="The links" compact />;
  if (!links?.length) return null;
  return (
    <Section id="open-links" icon="link" title="Open links" count={links.length}>
      <ul className="divide-y divide-line">
        {links.map((link) => {
          const what = described(link);
          return (
            <li key={link.id} className="flex items-center gap-3 py-2 text-[13px]">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{what}</p>
                <p className="text-xs text-muted">
                  Made {formatDateTime(link.created_at)} · works until {formatDateTime(link.expires_at)}
                </p>
              </div>
              <button
                type="button"
                className="btn btn-sm btn-ghost-danger"
                aria-label={`Withdraw: ${what}, made ${formatDateTime(link.created_at)}`}
                disabled={withdraw.isPending}
                onClick={() => setWithdrawing(link)}
              >
                Withdraw
              </button>
            </li>
          );
        })}
      </ul>
      <ConfirmDialog
        open={withdrawing !== null}
        title={withdrawing ? `Withdraw this link: ${described(withdrawing)}?` : ""}
        message="Whoever has it can no longer use it. To let them in, make a new link."
        confirmText="Withdraw"
        busy={withdraw.isPending}
        onCancel={() => setWithdrawing(null)}
        onConfirm={() => {
          if (!withdrawing) return;
          const id = withdrawing.id;
          setWithdrawing(null);
          void run(() => withdraw.mutateAsync(id), "Link withdrawn");
        }}
      />
    </Section>
  );
}
