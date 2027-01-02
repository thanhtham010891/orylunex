import { expect } from "@playwright/test";
import { test } from "./signedIn";
import { fixToday } from "./today";

test("a schedule creates its first run at once, and the next when it is done", async ({ page, request }) => {
  await fixToday(page, request);
  const title = `Report ${Date.now()}`;
  await page.goto("/schedules/new");
  await page.getByLabel("Title").fill(title);
  await page.getByRole("radio", { name: /^After the current one is done/ }).check();
  await page.getByLabel("Frequency").selectOption("daily");
  await page.getByRole("button", { name: "Create schedule" }).click();

  const runs = page.getByRole("list", { name: "Runs, newest first" });
  await expect(runs.getByRole("link")).toHaveCount(1);
  await runs.getByRole("link", { name: /^#1/ }).click();
  await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  await page.getByRole("combobox", { name: "Status" }).first().selectOption({ label: "Done" });
  await expect(page.getByText("Status: Done")).toBeVisible();

  await page.goBack();
  await expect(runs.getByRole("link")).toHaveCount(2);
  await expect(runs.getByRole("link", { name: /^#2/ })).toBeVisible();
});

test("a task cannot be done while a task that blocks it is open", async ({ page, request }) => {
  const add = async (title: string) =>
    (await (await request.post("/api/tasks", { data: { title } })).json()) as { id: number; version: number };
  const stamp = Date.now();
  const first = await add(`First ${stamp}`);
  const then = await add(`Then ${stamp}`);
  await request.post(`/api/tasks/${then.id}/dependencies`, { data: { blocked_by_id: first.id } });

  await page.goto(`/tasks/${then.id}`);
  const status = page.getByRole("combobox", { name: "Status" }).first();
  await expect(status.getByRole("option", { name: "Done (blocked)" })).toBeDisabled();

  await request.patch(`/api/tasks/${first.id}`, { data: { status: "done", version: first.version } });
  await page.reload();
  await status.selectOption({ label: "Done" });
  await expect(page.getByText("Status: Done")).toBeVisible();
});

test("saving over someone else's change asks which values to keep", async ({ page, request }) => {
  const created = await request.post("/api/projects", { data: { name: `Shared ${Date.now()}` } });
  const { id, version } = (await created.json()) as { id: number; version: number };
  await page.goto(`/projects/${id}/edit`);
  const mine = `Mine ${Date.now()}`;
  await page.locator("#name").fill(mine);
  // Someone else saves the same field meanwhile: another one, the form would take over by itself.
  await request.patch(`/api/projects/${id}`, { data: { name: `Theirs ${Date.now()}`, version } });

  await page.getByRole("button", { name: "Save changes" }).click();
  const dialog = page.getByRole("dialog", { name: "This project was changed by someone else" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Keep my changes" }).click();
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText(mine);
  const saved = (await (await request.get(`/api/projects/${id}`)).json()) as { name: string; version: number };
  expect(saved).toMatchObject({ name: mine, version: 3 });
});

test("tasks are added one after the other without leaving the list", async ({ page, request }) => {
  const name = `Quick ${Date.now()}`;
  const project = (await (await request.post("/api/projects", { data: { name } })).json()) as { id: number };
  await page.goto(`/projects/${project.id}/tasks`);
  const line = page.getByRole("combobox", { name: "Add a task" });
  await line.click();
  await page.keyboard.type("Write the notes !high");
  await page.keyboard.press("Enter");
  await expect(line).toHaveValue("");
  await page.keyboard.type("Send them");
  await page.keyboard.press("Enter");
  const list = page.getByRole("list", { name: "Tasks" });
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(list.getByRole("listitem").filter({ hasText: "Write the notes" }).getByText("High")).toBeVisible();
  await expect(line).toBeFocused();
  await page.getByRole("button", { name: "Open", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Send them", level: 1 })).toBeVisible();
});
