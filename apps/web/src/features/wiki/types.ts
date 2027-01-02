import type { components } from "../../shared/api/schema";
import type { TimelineEvent } from "../../shared/ui/ActivityTimeline";

type Schemas = components["schemas"];

/** A page as the tree shows it. */
export type PageTitle = Schemas["PageTitleOut"];
/** A page in a list, with a line of its text. */
export type PageExcerpt = Schemas["ExcerptOut"];
export type WikiPage = Schemas["PageOut"];
export type TrashedPage = Schemas["TrashedPageOut"];
/** What one change did to the text of a page. */
export type TextChange = Schemas["TextChangeOut"];
export type PageCreate = Schemas["PageCreate"];
/** Below which page (null: at the top), right before or after one there, or last without them. */
export type Place = Schemas["PlaceIn"];
export type PageChanges = Partial<Pick<WikiPage, "title" | "text" | "tags">>;

interface Named {
  id: number;
  title: string;
}
interface Change<T> {
  from: T;
  to: T;
}

/** Who agreed to it, when an agent had to ask. */
interface Agreed {
  agreed_by?: { name: string };
}

/** An entry of the history of a page (the shapes: history/models.py). */
export type PageEvent = TimelineEvent &
  (
    | { type: "created"; changes: { title: string } }
    | {
        type: "updated";
        /** `text`: the lengths of both, and whether only boxes were ticked. */
        changes: {
          title?: Change<string>;
          tags?: Change<string[]>;
          text?: Change<number> & { ticked?: true };
        } & Agreed;
      }
    | { type: "trashed"; changes: { with?: Named; project?: { name: string } | null } & Agreed }
    | { type: "restored"; changes: { with?: Named } }
    | { type: "moved"; changes: { parent: Change<Named | null> } & Agreed }
    | { type: "confirmed" | "confirmation_removed"; changes: Record<string, never> }
    | { type: "attachment_added" | "attachment_deleted"; changes: { filename: string; size: number } }
    | { type: "commented"; changes: { body: string } }
  );
