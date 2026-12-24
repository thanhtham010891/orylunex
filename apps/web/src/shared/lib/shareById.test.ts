import { describe, expect, it } from "vitest";
import { sharePagesById } from "./shareById";

interface Item {
  id: number;
  title: string;
  tags: string[];
}
const item = (id: number, title = `Item ${id}`): Item => ({ id, title, tags: ["a"] });
const data = (...pages: Item[][]) => ({
  pages: pages.map((items) => ({ items, total: 9 })),
  pageParams: pages.map((_, i) => i * 3),
});
const items = (d: ReturnType<typeof data>) => d.pages.flatMap((page) => page.items);

describe("sharePagesById", () => {
  const before = data([item(1), item(2), item(3)], [item(4), item(5), item(6)]);

  it("keeps everything when nothing changed", () => {
    expect(sharePagesById(before, structuredClone(before))).toBe(before);
  });

  it("keeps the items that moved, within a page and across pages", () => {
    const after = sharePagesById(before, data([item(2), item(3), item(4)], [item(5), item(6), item(1)]));
    const [one, ...rest] = items(before);
    expect(items(after).every((t, i) => t === [...rest, one][i])).toBe(true);
  });

  it("replaces only the item that was edited, and keeps the page it is not on", () => {
    const after = sharePagesById(before, data([item(1), item(2, "New title"), item(3)], [item(4), item(5), item(6)]));
    expect(items(after)[1]).toEqual(item(2, "New title"));
    expect(items(after).filter((t, i) => t === items(before)[i])).toHaveLength(5);
    expect(after.pages[1]).toBe(before.pages[1]);
  });

  it("takes added items, drops removed ones, and follows the total", () => {
    const next = data([item(7), item(1), item(2)]);
    const after = sharePagesById(before, next);
    expect(after).toEqual(next);
    expect(items(after)[1]).toBe(items(before)[0]);
    const recounted = structuredClone(before);
    recounted.pages.forEach((page) => (page.total = 10));
    expect(sharePagesById(before, recounted).pages.map((page) => page.total)).toEqual([10, 10]);
  });
});
