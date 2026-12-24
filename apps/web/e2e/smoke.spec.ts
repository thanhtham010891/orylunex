import { expect } from "@playwright/test";
import { test } from "./signedIn";

// Create a task, change its status, see it on the board, delete it, restore it.
test("a task's life: create, change status, board, trash, restore", async ({ page }) => {
  const title = `Smoke ${Date.now()}`;

  await page.goto("/");
  await page.getByRole("link", { name: "Add task" }).click();
  await page.getByLabel(/^Title/).fill(title);
  await page.getByRole("button", { name: "Create task" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await page.goto("/");
  const row = page.getByRole("listitem").filter({ hasText: title });
  await expect(row).toBeVisible();

  await page.getByRole("tab", { name: "Board" }).click();
  const card = page.getByRole("region", { name: "Open" }).getByRole("listitem").filter({ hasText: title });
  await expect(card).toBeVisible();
  // The column names its status: the card's menu shows once pointed at.
  await expect(card.getByRole("combobox", { name: "Status" })).toBeHidden();
  await card.hover();
  await card.getByRole("combobox", { name: "Status" }).selectOption({ label: "In progress" });
  await expect(
    page.getByRole("region", { name: "In progress" }).getByRole("listitem").filter({ hasText: title }),
  ).toBeVisible();
  await expect(card).toHaveCount(0);

  await page.getByRole("tab", { name: "List" }).click();
  await page.getByRole("button", { name: `Delete "${title}"` }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Move to trash" }).click();
  await expect(page.getByText(`"${title}" moved to trash`)).toBeVisible();
  await expect(row).toHaveCount(0);

  // The trash page is loaded lazily.
  await page.getByRole("link", { name: /^Trash/ }).click();
  const deleted = page.getByRole("list", { name: "Deleted tasks" }).getByRole("listitem").filter({ hasText: title });
  await expect(deleted).toBeVisible();
  await page.getByRole("button", { name: `Restore "${title}"` }).click();
  await expect(page.getByText(`"${title}" restored`)).toBeVisible();
  await expect(deleted).toHaveCount(0);

  await page.getByRole("navigation", { name: "Home" }).getByRole("link", { name: /^Home/ }).click();
  await expect(page.getByRole("listitem").filter({ hasText: title })).toBeVisible();
});
