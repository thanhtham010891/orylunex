import { describe, expect, it } from "vitest";
import { makeTitle, PAGES } from "./testing";
import { allRows, branchOf, fits, pathTo, placeName, placeOf, stepped, treeOf } from "./tree";

const tree = treeOf(PAGES);

describe("the tree of a wiki", () => {
  it("knows what is above and below a page, and lists all in order", () => {
    expect(pathTo(tree, 6).map((p) => p.title)).toEqual(["Release", "Server"]);
    expect(branchOf(tree, 4)).toEqual([4, 5, 6]);
    expect(allRows(tree).map(({ page, level }) => [page.id, level])).toEqual([
      [1, 1],
      [2, 2],
      [3, 2],
      [4, 1],
      [5, 2],
      [6, 3],
      [7, 1],
    ]);
    expect(placeName(tree, 5)).toBe("Release › Server");
    expect(placeName(tree, null)).toBe("Top of the wiki");
  });

  it("lets a page go neither into its own branch nor below the fourth level with what it holds", () => {
    expect(fits(tree, 4, 6)).toBe(false);
    expect(fits(tree, 7, 6)).toBe(true);
    expect(fits(tree, 1, 6)).toBe(false); // its pages would be at the fifth
    expect(fits(tree, null, 6)).toBe(true);
    expect(fits(treeOf([...PAGES, makeTitle(8, "Restore", 6)]), null, 8)).toBe(false);
  });

  it("says where a page is so that it can be put back there", () => {
    expect(placeOf(tree, 2)).toEqual({ parent_id: 1, before: 3 });
    expect(placeOf(tree, 3)).toEqual({ parent_id: 1, after: 2 });
    expect(placeOf(tree, 6)).toEqual({ parent_id: 5 });
  });

  it("goes one step among its neighbours, and no further than the ends", () => {
    expect(stepped(tree, 4, -1)).toEqual({ parent_id: null, before: 1 });
    expect(stepped(tree, 4, 1)).toEqual({ parent_id: null, after: 7 });
    expect(stepped(tree, 1, -1)).toBeNull();
    expect(stepped(tree, 7, 1)).toBeNull();
  });
});
