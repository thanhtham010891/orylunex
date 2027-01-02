import { expect } from "@playwright/test";
import { test } from "./signedIn";
import { fixToday } from "./today";

test("the theme button switches the theme, and a reload keeps it", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(await background()).toBe("rgb(12, 12, 14)");
  await page.reload();
  await expect(page.getByRole("button", { name: "Switch to light theme" })).toBeVisible();
  expect(await background()).toBe("rgb(12, 12, 14)");
});

test("the keyboard can skip the sidebar, and a new page takes the focus", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("link", { name: /^Trash/ }).click();
  await expect(page.getByRole("heading", { name: "Trash", level: 1 })).toBeVisible();
  await expect(page.getByRole("main")).toBeFocused();
  // A form keeps the focus on its first field.
  await page.goto("/");
  await page.getByRole("link", { name: "Add task" }).click();
  await expect(page.getByLabel(/^Title/)).toBeFocused();
});

test("a phone shows the due date of a task, and the time zone banner fits", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const title = `Phone ${Date.now()}`;
  const day = await fixToday(page, request);
  await page.goto("/");
  const text = page.getByText(/^Dates follow/);
  const button = page.getByRole("button", { name: /^(Use|Keep) / }).first();
  const [above, below] = [await text.boundingBox(), await button.boundingBox()];
  expect(above && below && above.y + above.height <= below.y).toBe(true);

  await request.post("/api/tasks", { data: { title, due: day(), priority: "high" } });
  await page.reload();
  const row = page.getByRole("list", { name: "Tasks" }).getByRole("listitem").filter({ hasText: title });
  await expect(row.getByText("Due today")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});

test("a phone gives a task's title the width, on its page and in a list", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const title = `Write the release notes ${Date.now()}`;
  const add = async (data: object) =>
    (await (await request.post("/api/tasks", { data })).json()) as { id: number; version: number };
  const task = await add({ title, priority: "high" });
  await request.patch(`/api/tasks/${task.id}`, { data: { version: task.version, status: "in_progress" } });

  await page.goto("/");
  const row = page.getByRole("list", { name: "Tasks" }).getByRole("listitem").filter({ hasText: title });
  const link = row.getByRole("link", { name: title, exact: true });
  // Nothing of it is cut, and its status is on the line of the other chips, once.
  expect(await link.evaluate((e) => e.scrollHeight <= e.clientHeight && e.scrollWidth <= e.clientWidth)).toBe(true);
  const status = row.getByText("In progress").filter({ visible: true });
  await expect(status).toHaveCount(1);
  const [name, chip, priority] = [
    await link.boundingBox(),
    await status.boundingBox(),
    await row.getByText("High").boundingBox(),
  ];
  expect(name && chip && name.y + name.height <= chip.y).toBe(true);
  expect(chip && priority && Math.abs(chip.y - priority.y)).toBeLessThan(6);

  await page.goto(`/tasks/${task.id}`);
  const edit = await page.getByRole("button", { name: "Edit title" }).boundingBox();
  const done = await page.getByRole("button", { name: "Mark as done" }).boundingBox();
  expect(edit && done && edit.y + edit.height <= done.y).toBe(true);
  expect(edit && edit.x + edit.width).toBeLessThanOrEqual(390);
});

test("a phone fits a list's views and its overdue count on one line", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const project = (await (await request.post("/api/projects", { data: { name: `Late ${Date.now()}` } })).json()) as {
    id: number;
  };
  await request.post("/api/tasks", { data: { title: "Late", project_id: project.id, due: "2020-01-02" } });
  await page.goto(`/projects/${project.id}/tasks`);
  await expect(page.getByRole("link", { name: "1 overdue" })).toBeInViewport();
  await expect(page.getByRole("tab", { name: "Calendar" })).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});

test("a phone shows work first, and opens the navigation as a drawer", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await request.post("/api/tasks", { data: { title: `Above the fold ${Date.now()}`, priority: "high" } });
  const settings = (await (await request.get("/api/settings")).json()) as { version: number; timezone: string };
  // Any save confirms the time zone, so its banner is gone.
  await request.patch("/api/settings", { data: { version: settings.version, timezone: settings.timezone } });
  await page.goto("/");
  const first = page.getByRole("list", { name: "Tasks" }).getByRole("listitem").first();
  expect((await first.boundingBox())?.y).toBeLessThan(450);

  // The sort and the status tabs fold behind a button that says whether a status is chosen; the search box, which
  // holds the other filters, stays in view.
  await expect(page.getByRole("combobox", { name: "Search tasks" })).toBeVisible();
  await expect(page.getByLabel("Sort tasks")).toBeHidden();
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByRole("tablist", { name: "Filter tasks" }).getByRole("tab", { name: "Open" }).click();
  await expect(page.getByRole("button", { name: "Filters (1)" })).toBeVisible();

  const menu = page.getByRole("button", { name: "Open menu" });
  await menu.click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Menu" })).toBeHidden();
  await expect(menu).toBeFocused();
  await menu.click();
  await page
    .getByRole("dialog", { name: "Menu" })
    .getByRole("link", { name: /^Trash/ })
    .click();
  await expect(page.getByRole("heading", { name: "Trash", level: 1 })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Menu" })).toBeHidden();
  await expect(page.getByRole("main")).toBeFocused();
  await menu.click();
  await page.mouse.click(370, 400);
  await expect(page.getByRole("dialog", { name: "Menu" })).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});

test("every page has the same width, the same edges and its title at the same height", async ({ page, request }) => {
  const id = async (path: string, data: object) =>
    ((await (await request.post(path, { data })).json()) as { id: number }).id;
  const project = await id("/api/projects", { name: `Even ${Date.now()}` });
  const task = await id("/api/tasks", { title: "Even", project_id: project, due: "2027-01-15" });
  const of = `/projects/${project}`;
  const scope = `?project=${project}`;
  const pages = [
    ...[of, `${of}/tasks`, `${of}/tasks?view=board`, `${of}/tasks?view=timeline`, `${of}/edit`, `${of}/orbit`],
    ...[`/waiting${scope}`, `/schedules${scope}`, `/milestones${scope}`, `/activity${scope}`, `/tasks/${task}`],
    ...["/tasks", "/tasks/new", "/schedules/new", "/projects/new", "/trash", "/settings", "/settings/agents"],
  ];
  for (const width of [1280, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    const found = new Map<string, string[]>();
    for (const path of pages) {
      await page.goto(path);
      const title = page.getByRole("main").getByRole("heading", { level: 1 });
      await expect(title).toBeVisible();
      const where = await page.getByRole("main").evaluate((main) => {
        const head = main.querySelector("header, nav[aria-label=Breadcrumb]") as HTMLElement;
        const { left, right } = head.getBoundingClientRect();
        // And what is below the title: no page is narrower than its head.
        const shown = [...(head.parentElement as HTMLElement).children].filter((e) => e.getBoundingClientRect().width);
        const last = (shown.at(-1) as Element).getBoundingClientRect();
        return JSON.stringify([left, right, Math.max(left, last.left), Math.min(right, last.right)]);
      });
      const top = await title.evaluate((h) => Math.round(h.getBoundingClientRect().top + window.scrollY));
      const key = `${where} ${top}`;
      found.set(key, [...(found.get(key) ?? []), path]);
    }
    expect([...found.values()], `${width} px: ${JSON.stringify([...found])}`).toHaveLength(1);
  }
});

test("every form fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/tasks/new", "/projects/new", "/schedules/new", "/settings"]) {
    await page.goto(path);
    await expect(page.getByRole("button", { name: /^(Create|Save)/ }).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), path).toBe(0);
    // Nor does a control stick out of the group it belongs to.
    const out = await page
      .locator("fieldset")
      .evaluateAll((groups) =>
        groups.flatMap((group) =>
          [...group.querySelectorAll("input, select, button")]
            .filter((e) => e.getBoundingClientRect().right > group.getBoundingClientRect().right)
            .map((e) => e.outerHTML.slice(0, 80)),
        ),
      );
    expect(out, path).toEqual([]);
  }
});

test("a wide description previewed stays inside the form", async ({ page }) => {
  await page.goto("/tasks/new");
  const form = page.getByRole("form", { name: "New task" });
  const width = (await form.boundingBox())?.width;
  const row = (cells: string) => `| ${cells} | ${cells} |`;
  const wide = "a_very_long_word_that_cannot_wrap_".repeat(6);
  await page
    .getByRole("combobox", { name: "Description" })
    .fill(["| A | B |", "|---|---|", row(wide), "", "```", wide.repeat(3), "```"].join("\n"));
  await page.getByRole("tab", { name: "Preview" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  expect((await form.boundingBox())?.width).toBe(width);
  const title = await page.getByLabel(/^Title/).boundingBox();
  const box = await form.boundingBox();
  expect(title && box && title.x + title.width <= box.x + box.width).toBe(true);
});

test("the keyboard shortcuts reach search, the new task form and their own list", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await page.keyboard.press("/");
  await expect(page.getByRole("combobox", { name: "Search tasks" })).toBeFocused();
  await page.keyboard.type("n?/");
  await expect(page.getByRole("combobox", { name: "Search tasks" })).toHaveValue("n?/");
  await page.getByRole("main").focus();
  await page.keyboard.press("n");
  await expect(page.getByRole("heading", { name: "New task" })).toBeVisible();
  // The n typed is not in the form.
  await expect(page.getByLabel(/^Title/)).toHaveValue("");
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await page.getByRole("main").focus();
  await page.keyboard.press("?");
  await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeHidden();
});

// Home was the Inbox: an old link opens it with its filters, and All tasks has a page of its own.
test("the first page is Home, an Inbox link opens it, and All tasks is its own page", async ({ page }) => {
  await page.goto("/inbox?q=report");
  await expect(page).toHaveURL(/\/\?q=report$/);
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await page.goto("/tasks");
  await expect(page).toHaveURL(/\/tasks$/);
  await expect(page.getByRole("heading", { name: "All tasks", level: 1 })).toBeVisible();
});

test("the menu of Add task stays on a phone's screen when a long project name pushes it to the left", async ({
  page,
  request,
}) => {
  const project = (await (
    await request.post("/api/projects", { data: { name: `A project with a long name ${Date.now()}` } })
  ).json()) as { id: number };
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto(`/projects/${project.id}/tasks`);
  await page.getByLabel("Add something else").click();
  const box = await page.getByRole("main").getByRole("link", { name: "Milestone", exact: true }).boundingBox();
  expect(box?.x).toBeGreaterThanOrEqual(0);
  expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(390);
});

test("a task's page fits a phone with a long project name, and its shown tab is not cut", async ({ page, request }) => {
  const name = `Unbroken${"name".repeat(7)}${Date.now()}`;
  const project = (await (await request.post("/api/projects", { data: { name } })).json()) as { id: number };
  const task = (await (
    await request.post("/api/tasks", { data: { title: "Long names", project_id: project.id } })
  ).json()) as { id: number };
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/tasks/${task.id}#attachments`);
  await page.getByLabel("Choose files to attach").setInputFiles({
    name: `${"a".repeat(80)}.txt`,
    mimeType: "text/plain",
    buffer: Buffer.from("text"),
  });
  // Loaded again, so the counts of the tabs come after the tab the address names is shown.
  await expect(page.getByRole("tab", { name: "Attachments 1" })).toBeVisible();
  await page.goto("about:blank");
  await page.goto(`/tasks/${task.id}#attachments`);
  await expect(page.getByRole("tab", { name: "Attachments 1" })).toBeInViewport({ ratio: 0.99 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});
