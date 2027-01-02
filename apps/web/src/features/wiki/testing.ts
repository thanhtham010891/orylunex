/** Test data of a wiki (used by tests only). */
import type { PageTitle, TrashedPage, WikiPage } from "./types";

const AT = "2026-12-01T00:00:00+00:00";
const alice = { id: 1, name: "alice", kind: "human" } as const;

export const makeTitle = (id: number, title: string, parent_id: number | null = null): PageTitle => ({
  id,
  title,
  parent_id,
  agreed: true,
  empty: false,
});

/** 1 Product (2 Buyers, 3 Prices), 4 Release (5 Server (6 Backup)), 7 Words. */
export const PAGES: PageTitle[] = [
  makeTitle(1, "Product"),
  makeTitle(2, "Buyers", 1),
  makeTitle(3, "Prices", 1),
  makeTitle(4, "Release"),
  makeTitle(5, "Server", 4),
  makeTitle(6, "Backup", 5),
  makeTitle(7, "Words"),
];

export const makePage = (fields: Partial<WikiPage> = {}): WikiPage => ({
  id: 1,
  title: "Product",
  text: "What we sell.",
  tags: [],
  project_id: 9,
  parent_id: null,
  below: [],
  old_texts: [],
  agreed: true,
  confirmed_by: null,
  confirmed_at: null,
  edited_by: alice,
  edited_at: AT,
  created_at: AT,
  updated_at: AT,
  deleted_at: null,
  trashed_with: null,
  version: 1,
  ...fields,
});

export const makeTrashedPage = (fields: Partial<TrashedPage> = {}): TrashedPage => ({
  id: 1,
  title: "Product",
  project_id: 9,
  pages: 1,
  trashed_with: null,
  deleted_at: AT,
  purge_at: null,
  ...fields,
});
