import { PanelHead } from "../../shared/ui/PanelHead";
import type { ReactNode } from "react";
import { blockingError } from "../../shared/api/refresh";
import { formatDay, plural } from "../../shared/lib/format";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { type Backups, isFirst, useBackups } from "./backupsApi";

/** Whether there is a backup of today, and where. The server makes them, and config.toml sets them. */
export function BackupsCard() {
  const { data, error } = useBackups();
  return (
    <section aria-labelledby="backups" className="card mt-6 grid gap-3 px-4 py-5 text-[13px] text-fg-2">
      <PanelHead padded id="backups" icon="layers" title="Daily backups" />
      {blockingError(error, data) ? (
        <QueryError error={error} what="Backups" compact />
      ) : data ? (
        <State {...data} />
      ) : (
        <SkeletonList count={1} />
      )}
    </section>
  );
}

const Code = ({ children }: { children: ReactNode }) => <code className="break-all">{children}</code>;

function State(backups: Backups) {
  const { kept, folder, latest, missing_files: missing, problem } = backups;
  if (kept === 0)
    return (
      <p>
        Off: <Code>backups_kept</Code> is 0.
      </p>
    );
  return (
    <>
      {problem && (
        <div role="alert" className="rounded-lg border border-danger/30 bg-danger-soft px-3 py-2.5 text-danger">
          <p className="font-medium">Orylunex could not make or find the backup of today. It tries again every hour.</p>
          <p className="mt-1 break-words">{problem}</p>
        </div>
      )}
      <p>
        {latest ? `The newest is of ${formatDay(latest)}.` : isFirst(backups) ? "The first one is being made." : ""}{" "}
        {kept === 1 ? "One is" : `Up to ${kept} are`} kept in <Code>{folder}</Code>.
      </p>
      {missing > 0 && (
        <p>
          {plural(missing, "attached file")} {missing === 1 ? "is" : "are"} not in it: lost or damaged before it was
          made.
        </p>
      )}
    </>
  );
}
