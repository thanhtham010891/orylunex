import { Fragment } from "react";
import { Link } from "react-router";
import { allShown, visible } from "../../shared/lib/allShown";
import { wikiHref } from "../../shared/lib/wikiHref";
import { BeforeAfter } from "../../shared/ui/BeforeAfter";
import { Collapsible } from "../../shared/ui/Collapsible";
import { Icon } from "../../shared/ui/Icon";
import { Markdown } from "../../shared/ui/Markdown";
import { MilestoneCode } from "../orbit";
import { fieldLabel, fieldValue, pageFieldLabel, pageFieldValue, taskKey, type TaskOfProposal } from "./describe";
import type { Change } from "./types";

export type Titles = Map<string, string>;

/** One short field, with the value before, when it is known, and after. */
function FieldChange({ label, before, after }: { label: string; before?: string; after: string }) {
  return (
    <p className="break-words text-fg-2">
      {label}:{" "}
      {before !== undefined && (
        <>
          <del>{before}</del>
          <span aria-hidden="true"> → </span>
        </>
      )}
      <ins className="font-medium text-fg no-underline">{after}</ins>
    </p>
  );
}

/** All that happens to one page of the wiki. */
export function PageChanges({ changes, project }: { changes: Change[]; project: number }) {
  const [first] = changes;
  if (!first?.page) return null;
  return (
    <>
      <Link
        to={wikiHref(project, first.page)}
        className="w-fit max-w-full font-medium break-words text-fg hover:text-primary"
      >
        #{first.page} {visible(first.title)}
      </Link>
      {changes.some((c) => c.act === "trash_page") && <p className="text-danger">Moves to the trash</p>}
      {changes
        .flatMap((c) => c.fields)
        .map((f) =>
          f.name === "text" ? (
            <BeforeAfter
              key={f.name}
              before={f.before ?? ""}
              after={f.after ?? ""}
              labels={["Text before", "Text after"]}
              title="What changes in the text"
            />
          ) : (
            <FieldChange
              key={f.name}
              label={pageFieldLabel(f.name)}
              before={f.name === "before" ? undefined : pageFieldValue(f.name, f.before)}
              after={pageFieldValue(f.name, f.after)}
            />
          ),
        )}
    </>
  );
}

export function TaskName({ of, titles }: { of: TaskOfProposal; titles: Titles }) {
  const title = titles.get(taskKey(of));
  if (!of.task) return <>{title ?? "a new task"}</>;
  return (
    <Link to={`/tasks/${of.task}`} className="text-fg hover:text-primary">
      #{of.task} {title}
    </Link>
  );
}

/** All that happens to one task: a new one with its fields in one line, or each field with the value before and after. */
export function TaskChanges({
  changes,
  titles,
  finished,
  project,
}: {
  changes: Change[];
  titles: Titles;
  finished: boolean;
  project: number;
}) {
  const [first] = changes;
  if (!first) return null;
  const made = changes.some((c) => c.act === "make");
  const fields = changes.flatMap((c) => c.fields).filter((f) => !(made && f.name === "title"));
  const short = fields.filter((f) => f.name !== "description");
  const has = (act: Change["act"]) => changes.some((c) => c.act === act);
  const blockers = (act: "link" | "unlink") =>
    changes.filter((c) => c.act === act).map((c) => ({ task: c.blocked_by, new: c.blocked_by_new }));
  return (
    <>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium break-words">
        {made && <span className="chip">New</span>}
        {first.milestone && (
          <span className="chip">
            <Icon name="diamond" className="size-3" />
            Milestone
          </span>
        )}
        <span className="min-w-0 break-words">
          <TaskName of={first} titles={titles} />
        </span>
      </p>
      {made && short.length > 0 && (
        <p className="text-fg-2">
          {short.map((f) => `${fieldLabel(f.name)}: ${fieldValue(f.name, f.after)}`).join(" · ")}
        </p>
      )}
      {!made &&
        short.map((f) => (
          <FieldChange
            key={f.name}
            label={fieldLabel(f.name)}
            before={fieldValue(f.name, f.before)}
            after={fieldValue(f.name, f.after)}
          />
        ))}
      {finished && first.milestone && first.task && <MilestoneCode project={project} task={first.task} />}
      {has("trash") && <p className="text-danger">Moves to the trash</p>}
      {has("attach") && <p className="text-fg-2">Gets a file</p>}
      <Blockers label="Waits for" of={blockers("link")} titles={titles} />
      <Blockers label="No longer waits for" of={blockers("unlink")} titles={titles} />
      {fields
        .filter((f) => f.name === "description")
        .map((f) =>
          made ? (
            <Collapsible key={f.name} compact counted>
              <Markdown text={f.after ?? ""} plugin={allShown} />
            </Collapsible>
          ) : (
            <BeforeAfter
              key={f.name}
              before={f.before ?? ""}
              after={f.after ?? ""}
              labels={["Description before", "Description after"]}
            />
          ),
        )}
    </>
  );
}

function Blockers({ label, of, titles }: { label: string; of: TaskOfProposal[]; titles: Titles }) {
  if (!of.length) return null;
  return (
    <p className="text-fg-2">
      {label}{" "}
      {of.map((blocker, i) => (
        <Fragment key={taskKey(blocker)}>
          {i > 0 && ", "}
          <TaskName of={blocker} titles={titles} />
        </Fragment>
      ))}
    </p>
  );
}
