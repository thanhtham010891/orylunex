import { expect } from "@playwright/test";
import { test } from "./signedIn";
import { fixToday } from "./today";

test("no page breaks its Content-Security-Policy", async ({ page, request }) => {
  const today = await fixToday(page, request);
  const project = (await (await request.post("/api/projects", { data: { name: `CSP ${Date.now()}` } })).json()) as {
    id: number;
  };
  const task = (await (
    await request.post("/api/tasks", {
      data: {
        title: "Styled",
        project_id: project.id,
        due: today(),
        description: "## Plan\n\n- [ ] **one** [link](https://example.com)\n\n| A | B |\n|---|---|\n| 1 | 2 |",
      },
    })
  ).json()) as { id: number };
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { cspViolations: string[] }).cspViolations = seen;
    document.addEventListener("securitypolicyviolation", (e) => seen.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
  const visits = [
    "/",
    `/tasks/${task.id}`,
    `/projects/${project.id}/tasks?view=board`,
    `/projects/${project.id}/tasks?view=timeline`,
    `/projects/${project.id}/tasks?view=calendar`,
    "/schedules/new",
    "/settings",
    "/settings/account",
    "/settings/people",
  ];
  for (const path of visits) {
    await page.goto(path);
    // Not "networkidle": the stream of changes stays open.
    await expect(page.getByRole("main")).toBeVisible();
    await expect(page.locator("[aria-busy=true]")).toHaveCount(0);
    expect(await page.evaluate(() => (window as unknown as { cspViolations: string[] }).cspViolations), path).toEqual(
      [],
    );
  }
  // The theme script ran before the page: it is allowed by its hash.
  expect(await page.evaluate(() => document.documentElement.dataset.theme)).toMatch(/^(light|dark)$/);
  // The markdown preview is a lazy chunk.
  await page.goto("/tasks/new");
  await page.getByRole("combobox", { name: "Description" }).fill("**bold**");
  await page.getByRole("tab", { name: "Preview" }).click();
  await expect(page.getByRole("tabpanel").getByText("bold")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { cspViolations: string[] }).cspViolations)).toEqual([]);
});
