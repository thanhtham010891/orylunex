import type { ReactNode } from "react";
import { formatBytes } from "../../shared/lib/format";
import { ActivityTimeline, type DescribedEvent, Quoted as Q } from "../../shared/ui/ActivityTimeline";
import { OldText, type Restore, WhatChanged } from "../../shared/ui/OldText";
import { Section } from "../../shared/ui/Section";
import { usePageHistory, useTextChange } from "./api";
import { TOP } from "./tree";
import type { PageEvent, WikiPage } from "./types";

function PageOldText({ page, event, restore }: { page: WikiPage; event: number; restore: Restore }) {
  return <OldText query={useTextChange(page.id, event)} current={page.text} name="text" restore={restore} />;
}

/** What an edit changed; `old`: its old text, when that can still be read. */
function edited({ title, tags, text }: Extract<PageEvent, { type: "updated" }>["changes"], old: ReactNode) {
  const lines: ReactNode[] = [];
  if (title)
    lines.push(
      <>
        Renamed it from <Q>{title.from}</Q> to <Q>{title.to}</Q>
      </>,
    );
  if (text?.ticked) lines.push("Ticked or unticked a box");
  else if (text)
    lines.push(text.from === 0 ? "Wrote the text" : text.to === 0 ? "Removed the text" : "Changed the text");
  if (tags) lines.push(`Changed the tags: ${tags.from.join(", ") || "none"} → ${tags.to.join(", ") || "none"}`);
  const gone = text && !text.ticked && text.from > 0 && !old;
  return { lines, more: gone ? <p className="mt-0.5 text-xs text-muted">The text before was not kept</p> : old };
}

function describe(event: PageEvent, page: WikiPage, restore: Restore): DescribedEvent {
  const along = (what: string, above?: { title: string }) =>
    above ? (
      <>
        {what} with <Q>{above.title}</Q>
      </>
    ) : (
      what
    );
  switch (event.type) {
    case "created":
      return { icon: "plus", lines: ["Created the page"] };
    case "updated": {
      const old = page.old_texts.includes(event.id) && event.changes.text?.from !== 0 && (
        <WhatChanged>
          <PageOldText page={page} event={event.id} restore={restore} />
        </WhatChanged>
      );
      return { icon: "edit", ...edited(event.changes, old) };
    }
    case "moved":
      return {
        icon: "layers",
        lines: [
          <>
            Moved it to <Q>{event.changes.parent.to?.title ?? TOP}</Q>
          </>,
        ],
      };
    case "confirmed":
      return { icon: "check", lines: ["Confirmed the page"] };
    case "confirmation_removed":
      return { icon: "x", lines: ["Took the confirmation back"] };
    case "trashed":
      return { icon: "trash", lines: [along("Moved it to the trash", event.changes.with)] };
    case "restored":
      return { icon: "rotate", lines: [along("Took it out of the trash", event.changes.with)] };
    case "attachment_added":
      return {
        icon: "paperclip",
        lines: [
          <>
            Attached <Q>{event.changes.filename}</Q> ({formatBytes(event.changes.size)})
          </>,
        ],
      };
    case "attachment_deleted":
      return {
        icon: "trash",
        lines: [
          <>
            Deleted the file <Q>{event.changes.filename}</Q>
          </>,
        ],
      };
    case "commented":
      return { icon: "message", lines: ["Commented"] };
  }
}

/** With who agreed to it, when an agent had to ask. */
function agreed(event: PageEvent, described: DescribedEvent): DescribedEvent {
  const by = "agreed_by" in event.changes && event.changes.agreed_by;
  return by ? { ...described, lines: [...described.lines, `Agreed to by ${by.name}`] } : described;
}

/** All that happened to a page, newest first; a change of the text opens what it replaced, which `restore` puts back. */
export function PageHistory({ page, restore }: { page: WikiPage; restore: Restore }) {
  const history = usePageHistory(page.id);
  return (
    <Section
      id="page-history"
      icon="rotate"
      title="History"
      count={history.total || undefined}
      bodyClassName="px-4 py-4"
    >
      <ActivityTimeline history={history} describe={(event) => agreed(event, describe(event, page, restore))} />
    </Section>
  );
}
