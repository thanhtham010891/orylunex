import { useState } from "react";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Field } from "../../shared/ui/FormFields";
import { useActionToast } from "../../shared/ui/Toast";
import { TrashedList } from "../../shared/ui/TrashedList";
import { ProjectChip } from "../tasks";
import { usePurgePage, useRestorePage } from "./api";
import type { TrashedPage } from "./types";

type ProjectRef = Parameters<typeof ProjectChip>[0]["project"];

/** Pages in the trash, each with those that went along with it. One whose project was deleted asks for another
 * (`projects`). `canPurge`: who may delete them for good. */
export function TrashedPages({
  pages,
  projects,
  canPurge,
}: {
  pages: TrashedPage[];
  projects: ProjectRef[];
  canPurge: boolean;
}) {
  const restore = useRestorePage();
  const purge = usePurgePage();
  const { toast, run } = useActionToast();
  const [homeless, setHomeless] = useState<TrashedPage | null>(null);
  const [chosen, setChosen] = useState("");
  const withInside = ({ title, pages: count }: TrashedPage) =>
    `"${title}"${count > 1 ? ` and the ${plural(count - 1, "page")} inside` : ""}`;

  return (
    <>
      <TrashedList
        items={pages}
        label="Deleted pages"
        icon="book"
        meta={(page) => {
          const project = projects.find((p) => p.id === page.project_id);
          const along = pages.find((p) => p.id === page.trashed_with)?.title;
          return (
            <>
              {project && <ProjectChip project={project} />}
              {page.pages > 1 && <span>{page.pages} pages ·</span>}
              {page.trashed_with !== null && <span>With {along ? `“${along}”` : `#${page.trashed_with}`} ·</span>}
            </>
          );
        }}
        restore={(id) => restore.mutateAsync({ id })}
        restoring={restore.isPending}
        ask={(page) => {
          if (page.project_id !== null) return false;
          if (projects.length) setHomeless(page);
          else toast("Create a project first: a page is always in one.", { type: "error" });
          return true;
        }}
        purge={
          canPurge
            ? {
                run: purge.mutateAsync,
                warning: (page) => `${withInside(page)} will be permanently deleted.`,
                done: "Page deleted permanently",
              }
            : undefined
        }
      />
      <ConfirmDialog
        open={homeless !== null}
        danger={false}
        title="Restore to which project?"
        message={homeless ? `The project of ${withInside(homeless)} was deleted.` : ""}
        confirmText="Restore"
        busy={restore.isPending}
        onCancel={() => setHomeless(null)}
        onConfirm={() => {
          if (!homeless) return;
          const project = Number(chosen) || projects[0]?.id;
          void run(() => restore.mutateAsync({ id: homeless.id, project }), `"${homeless.title}" restored`).then(() =>
            setHomeless(null),
          );
        }}
      >
        <div className="mb-5">
          <Field id="restore-to" label="Project">
            <select
              id="restore-to"
              className="input"
              value={chosen || projects[0]?.id}
              onChange={(event) => setChosen(event.target.value)}
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </ConfirmDialog>
    </>
  );
}
