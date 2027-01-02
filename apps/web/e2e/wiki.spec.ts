import { expect, type Page } from "@playwright/test";
import { test } from "./signedIn";

/** The pages of the tree, each with how deep it is, as they stand. */
const rows = (page: Page) =>
  page
    .locator("[data-tree] [data-row]")
    .evaluateAll((all) =>
      all.map((row) => `${parseInt((row as HTMLElement).style.paddingLeft) / 14} ${row.textContent.replace("⋯", "")}`),
    );

test("a wiki is written, put in order by hand, and read on a phone", async ({ page, request }) => {
  const made = await request.post("/api/projects", { data: { name: `Wiki ${Date.now()}` } });
  const { id: project } = (await made.json()) as { id: number };
  const wiki = `/projects/${project}/wiki`;

  await page.goto(wiki);
  await page.getByRole("link", { name: "New page" }).click();
  await page.getByLabel("Title").fill("Giảm giá");
  await page.getByLabel("Text", { exact: true }).fill("Mỗi vé chỉ nhận **một** mã.");
  await page.getByRole("button", { name: "Create page" }).click();
  await expect(page.getByRole("heading", { name: "Giảm giá", level: 1 })).toBeVisible();
  for (const title of ["Product", "Release"])
    expect((await request.post(`/api/projects/${project}/wiki`, { data: { title } })).status()).toBe(201);
  await page.reload();
  const tree = page.getByRole("region", { name: "Pages of the wiki" });
  await expect(tree.getByRole("link")).toHaveCount(3);

  // The sidebar is folded to its icons, and the tree stands between it and the page.
  const edge = async (of: typeof tree) => (await of.boundingBox()) ?? { x: 0, width: 0, y: 1, height: 0 };
  const side = await edge(page.getByRole("complementary", { name: "Sidebar" }));
  expect([side.width, await edge(tree)]).toEqual([56, { x: 56, y: 0, width: 272, height: 720 }]);
  expect((await edge(page.getByRole("heading", { level: 1 }))).x).toBeGreaterThan(56 + 272);

  // Into the middle of a page, then before the first.
  const row = (title: string) => tree.locator("[data-row]").filter({ hasText: title });
  await row("Giảm giá").dragTo(row("Product"));
  await expect.poll(() => rows(page)).toEqual(["0 Product", "1 Giảm giá", "0 Release"]);
  await row("Release").dragTo(row("Product"), { targetPosition: { x: 60, y: 2 } });
  await expect.poll(() => rows(page)).toEqual(["0 Release", "0 Product", "1 Giảm giá"]);
  await page.getByRole("button", { name: "Undo" }).last().click();
  await expect.poll(() => rows(page)).toEqual(["0 Product", "1 Giảm giá", "0 Release"]);

  // Typed without accents.
  await page.getByLabel("Search the wiki").fill("giam gia");
  await expect(tree.getByRole("status")).toHaveText("1 page");
  await expect(tree.locator("mark").first()).toHaveText("Giảm giá");

  await page.setViewportSize({ width: 390, height: 800 });
  await expect(tree).toBeHidden();
  await page.getByRole("link", { name: "All pages" }).click();
  await expect(page).toHaveURL(wiki);
  await tree.getByRole("button", { name: "Clear the search" }).click();
  await tree.getByRole("link", { name: "Release" }).click();
  await expect(page.getByRole("heading", { name: "Release", level: 1 })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});
