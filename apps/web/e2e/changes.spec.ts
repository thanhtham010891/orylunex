import { expect } from "@playwright/test";
import { test } from "./signedIn";

test("what somebody else changes shows on an open page before it asks by itself", async ({ page, request }) => {
  const name = `Live ${Date.now()}`;
  const project = (await (await request.post("/api/projects", { data: { name } })).json()) as { id: number };
  const add = (title: string) => request.post("/api/tasks", { data: { title, project_id: project.id } });
  await add("Shown first");
  const listening = page.waitForResponse("**/api/changes");
  await page.goto(`/projects/${project.id}/tasks`);
  await expect(page.getByText("Shown first").first()).toBeVisible();
  expect((await listening).status()).toBe(200);
  // Past the reload that the page's own start may cause.
  await page.waitForTimeout(2_500);
  await add("Added elsewhere");
  // The page asks by itself every 10 seconds at most.
  await expect(page.getByText("Added elsewhere").first()).toBeVisible({ timeout: 5_000 });
});
