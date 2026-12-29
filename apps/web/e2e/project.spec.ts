import { expect } from "@playwright/test";
import { test } from "./signedIn";

// Deleting a project 404s its page while the delete finishes: the toast and the move to "/" must still happen.
test("deleting a project says so and goes to Home", async ({ page }) => {
  const name = `Project ${Date.now()}`;
  await page.goto("/projects/new");
  await page.getByRole("form", { name: "New project" }).getByLabel(/^Name/).fill(name);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  const views = page.getByRole("navigation", { name: "Projects" });
  await views.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Delete project" }).click();
  await expect(page.getByText("Project deleted")).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
});

test("the description of a project is edited on its Overview", async ({ page, request }) => {
  const response = await request.post("/api/projects", { data: { name: `Described ${Date.now()}` } });
  const { id } = (await response.json()) as { id: number };
  await page.goto(`/projects/${id}`);
  await page.getByRole("button", { name: /No description/ }).click();
  const field = page.getByRole("textbox", { name: "Description" });
  await field.fill("A **new** site");
  await field.press("ControlOrMeta+Enter");
  const description = page.getByRole("tabpanel", { name: "Description" });
  await expect(description.getByText("new")).toHaveJSProperty("tagName", "STRONG");
  await page.getByRole("tab", { name: /^History/ }).click();
  await expect(page.getByRole("tabpanel", { name: /^History/ }).getByText("Wrote the description")).toBeVisible();
});

test("an old description is read in the history and put back", async ({ page, request }) => {
  const made = await request.post("/api/projects", {
    data: { name: `Restored ${Date.now()}`, description: "Sell\nto a few" },
  });
  const { id, version } = (await made.json()) as { id: number; version: number };
  await request.patch(`/api/projects/${id}`, { data: { description: "Sell\nto all", version } });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/projects/${id}#history`);
  await page.getByRole("button", { name: "Show what changed" }).click();
  await expect(page.locator("del")).toContainText("to a few");
  await expect(page.locator("ins")).toContainText("to all");
  await page.getByRole("button", { name: "Restore the old text" }).click();
  const field = page.getByRole("textbox", { name: "Description" });
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("Sell\nto a few");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Description saved")).toBeVisible();
  await expect(page.getByRole("tabpanel", { name: "Description" })).toContainText("to a few");
  await page.getByRole("tab", { name: /^History/ }).click();
  await expect(page.getByText("Changed the description")).toHaveCount(2);
});
