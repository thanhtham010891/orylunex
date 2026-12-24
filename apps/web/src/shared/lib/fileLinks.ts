import type { ReactNode } from "react";

/** A file a text can name. */
export interface NamedFile {
  id: number;
  name: string;
  image: boolean;
}

/** How the files of one task are shown where they are named. */
export interface ShownFiles {
  /** One a text names as `[name](attachment:12)`. */
  show: ShowFile;
  /** One the history says was attached: its name, and when. */
  attached: (name: string, at: string) => ReactNode;
}

/** The files a text being written can name, and how new ones are added. */
export interface TextFiles extends ShownFiles {
  options: NamedFile[];
  /** Uploads files and returns those that were stored; it tells the user about the others. */
  add: (files: File[]) => Promise<NamedFile[]>;
  /** The name of the file being uploaded; null when none is. */
  adding: string | null;
  /** The extensions that can be chosen, as an `<input>` takes them. */
  accept: string;
}

/** How a text shows file `id`, called `label` there: as a picture (`![…](…)`) or as a link. */
export type ShowFile = (id: number, label: ReactNode, picture: boolean) => ReactNode;

const ADDRESS = /^attachment:([1-9][0-9]{0,14})$/;

/** The number of the file an address in a text names; null for any other address. */
export function fileIdOf(url: string | undefined): number | null {
  const match = ADDRESS.exec(url ?? "");
  return match ? Number(match[1]) : null;
}

/** How a text names a file: an image as a picture, any other as a link. What markdown would read in its name is
 * escaped; an underscore inside a word is not read. A `#12` or `@7` in it names no task and no agent: its mark is written
 * as an entity, which the server does not read as a mention. */
export function fileLink({ id, name, image }: NamedFile): string {
  const label = name
    .replace(/[\\`*[\]<>~&]|(?<![\p{L}\p{N}])_|_(?![\p{L}\p{N}])/gu, "\\$&")
    .replace(/[#@](?=\d)/g, (mark) => `&#${mark.charCodeAt(0)};`);
  return `${image ? "!" : ""}[${label}](attachment:${id})`;
}
