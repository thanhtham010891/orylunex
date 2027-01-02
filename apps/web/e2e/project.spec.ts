import { expect } from "@playwright/test";
import { test } from "./signedIn";

// Deleting a project 404s its page while the delete finishes: the toast and the move to "/" must still happen.
test("deleting a project says so and goes to Home", async ({ page }) => {
  const name = `Project ${Date.now()}`;
  await page.goto("/projects/new");
  await page.getByRole("form", { name: "New project" }).getByLabel(/^Name/).fill(name);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name })).toBeVisible();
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

test("rules by tag are added at the end of a long description, and undone", async ({ page, request }) => {
  const description = Array.from({ length: 120 }, (_, n) => `Line ${n}`).join("\n");
  const response = await request.post("/api/projects", { data: { name: `Ruled ${Date.now()}`, description } });
  const { id } = (await response.json()) as { id: number };
  await page.goto(`/projects/${id}`);
  await page.getByRole("button", { name: "Edit description" }).click();
  const field = page.getByRole("textbox", { name: "Description" });
  const add = page.getByRole("button", { name: "Add rules by tag" });
  await add.click();
  await expect(field).toHaveValue(/Line 119\n\n## Rules by tag\n\n- `research`: [^]*finishes the task\.\n$/);
  await expect(field).toBeFocused();
  await expect(add).toBeHidden();
  expect(await field.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop)).toBeLessThan(5);
  await field.press("ControlOrMeta+z");
  await expect(field).toHaveValue(description);
  await expect(add).toBeVisible();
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

test("an admin writes the configuration of orbit, is led to what is wrong, and a phone fits it", async ({
  page,
  request,
}) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Orbit ${Date.now()}` } })).json()) as {
    id: number;
  };
  await page.goto(`/projects/${project.id}/orbit#configuration`);
  const text = page.getByRole("textbox", { name: "orbit.toml" });
  await text.fill('repository = "https://me:hunter2@host/shop.git"\nbase_branch = "main"\nchek = "npm test"\n');
  await page.getByRole("button", { name: "Save" }).click();
  const wrong = page.getByRole("alert").filter({ hasText: "Not saved" });
  await expect(wrong).toContainText("did you mean check?");
  await expect(wrong).not.toContainText("hunter2");
  await wrong.getByRole("button", { name: "Line 3" }).click();
  await page.keyboard.type('check = "npm test"');
  await wrong.getByRole("button", { name: "Line 1" }).click();
  await page.keyboard.type('repository = "/work/shop"');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Configuration saved")).toBeVisible();
  expect((await page.reload())?.status()).toBe(200);
  await expect(text).toHaveValue('repository = "/work/shop"\nbase_branch = "main"\ncheck = "npm test"\n');
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
  await page.getByRole("link", { name: "Back to orbit" }).click();
  await expect(page.getByText("It begins with the first start")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});
