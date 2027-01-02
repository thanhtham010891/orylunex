import type { PageTitle, Place } from "./types";

/** As the server has it (wiki/models.py). */
export const MAX_LEVELS = 4;

/** The pages of a project by where they are. */
export interface Tree {
  page: (id: number) => PageTitle | undefined;
  /** The pages right below one (null: at the top), in their order. */
  below: (id: number | null) => PageTitle[];
}

export function treeOf(pages: PageTitle[]): Tree {
  const byId = new Map(pages.map((p) => [p.id, p]));
  const below = new Map<number | null, PageTitle[]>();
  for (const page of pages) below.set(page.parent_id, [...(below.get(page.parent_id) ?? []), page]);
  return { page: (id) => byId.get(id), below: (id) => below.get(id) ?? [] };
}

/** The pages above one, from the top down to its parent. */
export function pathTo(tree: Tree, id: number): PageTitle[] {
  const path: PageTitle[] = [];
  for (let at = tree.page(id)?.parent_id; at; at = tree.page(at)?.parent_id) {
    const page = tree.page(at);
    if (!page || path.includes(page)) break;
    path.unshift(page);
  }
  return path;
}

/** 1 for a page at the top, 0 for the top itself. */
export const levelOf = (tree: Tree, id: number | null) => (id === null ? 0 : pathTo(tree, id).length + 1);

/** A page and all below it, each after its parent. */
export const branchOf = (tree: Tree, id: number): number[] => [
  id,
  ...tree.below(id).flatMap((p) => branchOf(tree, p.id)),
];

/** How many levels a page takes with those below it. */
export const heightOf = (tree: Tree, id: number): number =>
  1 + Math.max(0, ...tree.below(id).map((p) => heightOf(tree, p.id)));

/** Every page with its level, as the open tree shows them. */
export const allRows = (tree: Tree, from: number | null = null, level = 1): { page: PageTitle; level: number }[] =>
  tree.below(from).flatMap((page) => [{ page, level }, ...allRows(tree, page.id, level + 1)]);

/** Whether page `id` (null: a new one) may go below `parent`: not into its own branch, and not too deep. */
export const fits = (tree: Tree, id: number | null, parent: number | null) =>
  (id === null || parent === null || !branchOf(tree, id).includes(parent)) &&
  levelOf(tree, parent) + (id === null ? 1 : heightOf(tree, id)) <= MAX_LEVELS;

/** Where a page is now, to put it back there. */
export function placeOf(tree: Tree, id: number): Place {
  const parent_id = tree.page(id)?.parent_id ?? null;
  const beside = tree.below(parent_id);
  const at = beside.findIndex((p) => p.id === id);
  const next = beside[at + 1];
  const last = beside[at - 1];
  return { parent_id, ...(next ? { before: next.id } : last ? { after: last.id } : {}) };
}

/** One step up or down among its neighbours; null at the end. */
export function stepped(tree: Tree, id: number, by: -1 | 1): Place | null {
  const parent_id = tree.page(id)?.parent_id ?? null;
  const beside = tree.below(parent_id);
  const other = beside[beside.findIndex((p) => p.id === id) + by];
  return other ? { parent_id, ...(by < 0 ? { before: other.id } : { after: other.id }) } : null;
}

export const TOP = "Top of the wiki";

/** A place in words: the titles down to it. */
export const placeName = (tree: Tree, id: number | null) =>
  id === null ? TOP : [...pathTo(tree, id), tree.page(id)].map((p) => p?.title).join(" › ");
