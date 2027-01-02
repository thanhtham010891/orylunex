import { useState } from "react";
import { plural } from "../../../shared/lib/format";
import { ConfirmDialog } from "../../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../../shared/ui/Toast";
import { useDismiss } from "../api";
import type { Team, Teammate } from "../types";

/** The teammates a PM made: what each is for, its model and its tasks. An admin may take one out. */
export function TeammateList({ team, project, admin }: { team: Team; project: number; admin: boolean }) {
  const [leaving, setLeaving] = useState<Teammate | null>(null);
  const dismiss = useDismiss();
  const { run } = useActionToast();
  const { teammates, lead } = team;
  const active = teammates.filter((t) => !t.disabled).length;
  return (
    <div className="grid gap-3 px-4 py-5">
      <h3 className="label">
        Teammates{" "}
        <span className="font-normal text-muted">
          {active} of {team.max_teammates}
        </span>
      </h3>
      {teammates.length === 0 ? (
        <p className="text-[13px] text-fg-2">None yet: the project manager makes them when its plan needs them.</p>
      ) : (
        <ul className="divide-y divide-line">
          {teammates.map((t) => (
            <li key={t.id} aria-label={t.name} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
              <div className="min-w-0 flex-1 text-[13px]">
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-medium break-words">{t.name}</span>
                  {t.disabled && <span className="chip text-fg-2">Disabled</span>}
                  {t.specialty && <span className="chip">{t.specialty}</span>}
                  {t.model && <span className="chip">{t.model}</span>}
                  {t.unfinished > 0 && (
                    <span className="text-xs text-muted">{plural(t.unfinished, "unfinished task")}</span>
                  )}
                </p>
                {t.about && <p className="mt-0.5 break-words text-fg-2">{t.about}</p>}
              </div>
              {admin && (
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  aria-label={`Dismiss ${t.name}`}
                  onClick={() => setLeaving(t)}
                >
                  Dismiss
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={leaving !== null}
        title={`Dismiss ${leaving?.name ?? ""}?`}
        message={`It leaves the team for good. ${lead && leaving?.unfinished ? `Its unfinished tasks go to ${lead.name}.` : "What it did stays in the history."}`}
        confirmText="Dismiss"
        busy={dismiss.isPending}
        onCancel={() => setLeaving(null)}
        onConfirm={() => {
          if (!leaving) return;
          setLeaving(null);
          void run(() => dismiss.mutateAsync({ project, actor: leaving.id }), `${leaving.name} left the team`);
        }}
      />
    </div>
  );
}
