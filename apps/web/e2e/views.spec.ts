import { expect } from "@playwright/test";
import { test } from "./signedIn";
import { fixToday } from "./today";

test("a card dragged to another column changes status and stays there", async ({ page, request }) => {
  const title = `Drag ${Date.now()}`;
  await request.post("/api/tasks", { data: { title } });
  await page.goto("/?view=board");
  const card = (column: string) =>
    page.getByRole("region", { name: column }).getByRole("listitem").filter({ hasText: title });
  // Sideways, at the height of the card: dragTo would scroll the top of the column into view between the press and
  // the move, and the drag would start from the card that scrolled under the mouse when this one is below the fold.
  await card("Open").hover();
  const from = await card("Open").boundingBox();
  const to = await page.getByRole("region", { name: "Pending" }).boundingBox();
  if (!from || !to) throw new Error("The card or the column is not shown");
  await page.mouse.down();
  await page.mouse.move(to.x + to.width / 2, from.y + from.height / 2, { steps: 5 });
  await page.mouse.up();
  await expect(page.getByText("Status: Pending")).toBeVisible();
  await expect(card("Pending")).toHaveCount(1);
  await expect(card("Open")).toHaveCount(0);
  await page.reload();
  await expect(card("Pending")).toHaveCount(1);
});

test("cards of a project keep the order they are dragged into", async ({ page, request }) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Order ${Date.now()}` } })).json()) as {
    id: number;
  };
  for (const title of ["Gamma", "Beta", "Alpha"])
    await request.post("/api/tasks", { data: { title, project_id: project.id } });
  await page.goto(`/projects/${project.id}/tasks?view=board`);
  const column = (name: string) => page.getByRole("region", { name }).getByRole("listitem");
  const card = (name: string, title: string) => column(name).filter({ hasText: title });
  /** Drops a card near the top (or the bottom) edge of another one. */
  const drag = async (from: string, title: string, to: string, beside: string, edge: "top" | "bottom") => {
    const box = await card(to, beside).boundingBox();
    if (!box) throw new Error(`no card ${beside}`);
    await card(from, title).dragTo(card(to, beside), {
      targetPosition: { x: box.width / 2, y: edge === "top" ? 5 : box.height - 5 },
    });
  };

  await expect(column("To do")).toContainText(["Alpha", "Beta", "Gamma"]);
  await drag("To do", "Gamma", "To do", "Beta", "top");
  await expect(column("To do")).toContainText(["Alpha", "Gamma", "Beta"]);
  await drag("To do", "Alpha", "To do", "Beta", "bottom");
  await expect(column("To do")).toContainText(["Gamma", "Beta", "Alpha"]);

  // To another column: first an empty one, then next to the card there.
  await card("To do", "Beta").dragTo(page.getByRole("region", { name: "On hold" }));
  await expect(page.getByText("Status: On hold")).toBeVisible();
  await drag("To do", "Alpha", "On hold", "Beta", "top");
  await expect(column("On hold")).toContainText(["Alpha", "Beta"]);

  // From the keyboard: the button keeps the focus as the card moves, so it can be pressed again.
  const down = page.getByRole("button", { name: 'Move "Alpha" down' });
  await expect(down).toHaveAttribute("aria-disabled", "false"); // the drop above is saved
  await down.focus();
  await page.keyboard.press("Enter");
  await expect(column("On hold")).toContainText(["Beta", "Alpha"]);
  await expect(down).toBeFocused();

  // Another order only changes the view.
  await page.getByLabel("Sort tasks").selectOption("title");
  await expect(column("On hold")).toContainText(["Alpha", "Beta"]);
  await page.getByLabel("Sort tasks").selectOption("manual");
  await page.reload();
  await expect(column("On hold")).toContainText(["Beta", "Alpha"]);
});

// The timeline draws only the rows near the window: every row must be there once it is scrolled to.
test("scrolling a long timeline reaches its last task", async ({ page, request }) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Long ${Date.now()}` } })).json()) as {
    id: number;
  };
  const day = (i: number) => `2027-0${1 + Math.floor(i / 28)}-${String((i % 28) + 1).padStart(2, "0")}`;
  for (let i = 0; i < 120; i++) {
    await request.post("/api/tasks", { data: { title: `Step ${i}`, due: day(i), project_id: project.id } });
  }
  await page.goto(`/projects/${project.id}/tasks?view=timeline`);
  const names = page.getByRole("list", { name: "Scheduled tasks" });
  await expect(names.getByRole("link", { name: "Step 0", exact: true })).toBeVisible();
  expect(await names.getByRole("listitem").count()).toBeLessThan(60);
  await page.mouse.move(400, 600);
  await page.mouse.wheel(0, 20_000);
  await expect(names.getByRole("link", { name: "Step 119" })).toBeInViewport();
  const [name, bar] = [
    await names.getByRole("link", { name: "Step 119" }).boundingBox(),
    await page.getByRole("link", { name: /^Step 119: / }).boundingBox(),
  ];
  // The name and the bar are on the same row.
  expect(name && bar && Math.abs(name.y + name.height / 2 - (bar.y + bar.height / 2))).toBeLessThan(2);
});

test("the timeline opens at today, and Today comes back to it", async ({ page, request }) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Today ${Date.now()}` } })).json()) as {
    id: number;
  };
  const inDays = await fixToday(page, request);
  for (const [title, due] of [
    ["Long ago", inDays(-90)],
    ["Now", inDays(0)],
    ["Far off", inDays(90)],
  ] as const)
    await request.post("/api/tasks", { data: { title, due, project_id: project.id } });
  await page.goto(`/projects/${project.id}/tasks?view=timeline`);
  const bar = (title: string) => page.getByRole("link", { name: new RegExp(`^${title}: `) });
  await expect(bar("Now")).toBeInViewport();
  await expect(bar("Long ago")).not.toBeInViewport();
  // The month of the first days shown keeps its name in view.
  const month = new Date(`${inDays()}T12:00:00Z`).toLocaleString("en-US", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  await expect(page.getByTestId("timeline-chart").getByText(month, { exact: true })).toBeInViewport();
  await bar("Far off").scrollIntoViewIfNeeded();
  await expect(bar("Now")).not.toBeInViewport();
  await page.getByRole("button", { name: "Today" }).click();
  await expect(bar("Now")).toBeInViewport();
  // On a phone the names leave room for the calendar.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(bar("Now")).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});

test("the priority and the due date of a task change in place", async ({ page, request }) => {
  const task = (await (await request.post("/api/tasks", { data: { title: `In place ${Date.now()}` } })).json()) as {
    id: number;
  };
  await page.goto(`/tasks/${task.id}`);
  await page.getByLabel("Priority").selectOption("high");
  await expect(page.getByText("Priority: High")).toBeVisible();
  await page.getByRole("button", { name: "None. Set due date" }).click();
  await page.getByLabel("Due date", { exact: true }).fill("2027-03-01");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Due date saved")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Change due date/ })).toBeFocused();
  await page.reload();
  await expect(page.getByRole("button", { name: /^Change due date: .*2027/ })).toBeVisible();
  await expect(page.getByLabel("Priority")).toHaveValue("high");
});

test("saving a later due date in the form offers to move the tasks that wait for it", async ({ page, request }) => {
  const stamp = Date.now();
  const add = async (data: object) => (await (await request.post("/api/tasks", { data })).json()) as { id: number };
  const first = await add({ title: `First ${stamp}`, due: "2027-03-01" });
  const next = await add({ title: `Next ${stamp}`, start_date: "2027-03-02", due: "2027-03-03" });
  await request.post(`/api/tasks/${next.id}/dependencies`, { data: { blocked_by_id: first.id } });

  await page.goto(`/tasks/${first.id}/edit`);
  await page.getByLabel("Due", { exact: true }).fill("2027-03-08");
  await page.getByRole("button", { name: "Save changes" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(`1 task waits for it`);
  await expect(dialog).toContainText(`Next ${stamp}`);
  await dialog.getByRole("button", { name: "Move 1 task" }).click();
  await expect(page.getByText(/^Moved 1 task by/)).toBeVisible();
  const moved = (await (await request.get(`/api/tasks/${next.id}`)).json()) as { due: string };
  expect(moved.due > "2027-03-03").toBe(true);
  await page.reload();
  await expect(page.getByRole("dialog")).toBeHidden(); // not offered again
});

test("a project's baseline shows how far its plan has moved", async ({ page, request }) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Kept ${Date.now()}` } })).json()) as {
    id: number;
  };
  const inDays = await fixToday(page, request);
  const task = (await (
    await request.post("/api/tasks", { data: { title: "Launch", due: inDays(7), project_id: project.id } })
  ).json()) as { id: number; version: number };
  await page.goto(`/projects/${project.id}/tasks?view=timeline`);
  const baseline = page.getByRole("region", { name: "Baseline" });
  await baseline.getByRole("button", { name: "Save baseline" }).click();
  await expect(page.getByText("Baseline saved with the dates of 1 task")).toBeVisible();

  await request.patch(`/api/tasks/${task.id}`, { data: { due: inDays(21), version: task.version } });
  await page.reload();
  await expect(baseline).toContainText(/\d+ (working )?days? later/);
  await expect(page.getByRole("link", { name: /^Launch: .*later than the baseline$/ })).toBeVisible();

  await baseline.getByRole("button", { name: "Remove" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(baseline).toContainText("No baseline yet");
});

test("a task dragged to another day of the calendar is due that day, and what follows it can move", async ({
  page,
  request,
}) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Month ${Date.now()}` } })).json()) as {
    id: number;
  };
  const add = async (data: object) =>
    (await (await request.post("/api/tasks", { data: { project_id: project.id, ...data } })).json()) as {
      id: number;
    };
  const month = "2030-06";
  const first = await add({ title: "Draft", due: `${month}-05` });
  const next = await add({ title: "Review", start_date: `${month}-10`, due: `${month}-11` });
  await request.post(`/api/tasks/${next.id}/dependencies`, { data: { blocked_by_id: first.id } });
  await add({ title: "Ship", type: "milestone", due: `${month}-30` }); // a Sunday: the last column

  await page.goto(`/projects/${project.id}/tasks?view=calendar&month=${month}`);
  const draft = page.getByRole("link", { name: "Draft" });
  await draft.dragTo(page.getByRole("cell", { name: /^Jun 7, 2030/ }));
  await expect(page.getByText("Due Jun 7, 2030")).toBeVisible();
  await expect(page.getByRole("cell", { name: /^Jun 7, 2030/ }).getByRole("link", { name: "Draft" })).toBeVisible();

  await page.getByRole("button", { name: "Move 1 task" }).click();
  await expect(page.getByRole("cell", { name: /^Jun 13, 2030/ }).getByRole("link", { name: "Review" })).toBeVisible();

  await page.getByRole("link", { name: "Review" }).press("Alt+ArrowLeft");
  await expect(page.getByRole("cell", { name: /^Jun 12, 2030/ }).getByRole("link", { name: "Review" })).toBeFocused();
  const review = (await (await request.get(`/api/tasks/${next.id}`)).json()) as { start_date: string; due: string };
  expect([review.start_date, review.due]).toEqual([`${month}-11`, `${month}-12`]);
  // On a phone the month is a list of the days with tasks, which fits the page.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  const days = page.getByRole("list", { name: "June 2030" });
  await expect(days.getByRole("listitem", { name: /Jun 12$/ }).getByRole("link", { name: "Review" })).toBeVisible();
  await expect(days.getByRole("listitem", { name: /Jun 30$/ }).getByRole("link", { name: "Ship" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBe(0);
});

test("Ctrl+K finds a project by a few letters and opens it", async ({ page, request }) => {
  const name = `Finder ${Date.now()}`;
  const project = (await (await request.post("/api/projects", { data: { name } })).json()) as { id: number };
  await page.goto("/");
  await page.getByRole("list", { name: "Tasks" }).or(page.getByText("No tasks")).first().waitFor();
  await page.keyboard.press("Control+k");
  // Typed at once: the box has the focus as soon as it shows, and no letter is lost.
  await page.keyboard.type(name.toLowerCase());
  await expect(page.getByRole("combobox", { name: "Find a task, a project or a page" })).toHaveValue(
    name.toLowerCase(),
  );
  const results = page.getByRole("listbox", { name: "Results" });
  await expect(results.getByRole("option")).toHaveCount(1);
  await expect(results.getByRole("option", { name, selected: true })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/projects/${project.id}$`));
  await expect(page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name })).toBeVisible();
});

test("several selected tasks change at once, and go to the trash together", async ({ page, request }) => {
  const project = (await (await request.post("/api/projects", { data: { name: `Many ${Date.now()}` } })).json()) as {
    id: number;
  };
  const add = async (title: string) =>
    (await (await request.post("/api/tasks", { data: { title, project_id: project.id } })).json()) as { id: number };
  const [a, b] = [await add("First"), await add("Second"), await add("Third")];
  await page.goto(`/projects/${project.id}/tasks`);
  await page.getByRole("button", { name: "Select" }).click();
  await page.getByRole("checkbox", { name: 'Select "First"' }).check();
  await page.getByRole("checkbox", { name: 'Select "Second"' }).check();
  const bar = page.getByRole("toolbar", { name: "Selected tasks" });
  await expect(bar).toContainText("2 selected");
  await bar.getByLabel("Set priority").selectOption("high");
  await bar.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText("Changed 2 tasks")).toBeVisible();
  for (const task of [a, b]) {
    const saved = (await (await request.get(`/api/tasks/${task?.id}`)).json()) as { priority: string };
    expect(saved.priority).toBe("high");
  }

  await bar.getByRole("button", { name: "Move to trash" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Move to trash" }).click();
  await expect(
    page.getByRole("list", { name: "Tasks" }).getByRole("link", { name: "Third", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "First", exact: true })).toBeHidden();
  await expect(bar).toBeHidden();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByRole("link", { name: "First", exact: true })).toBeVisible();
});

test("Activity follows the activity of every task as it comes, from the sidebar", async ({ page, request }) => {
  const stamp = Date.now();
  const first = (await (await request.post("/api/tasks", { data: { title: `Seen ${stamp}` } })).json()) as {
    id: number;
  };
  await page.goto("/");
  await page.getByRole("navigation", { name: "Home" }).getByRole("link", { name: "Activity" }).click();
  await expect(page).toHaveURL(/\/activity$/);
  const activity = page.getByRole("region", { name: "Activity" });
  await expect(activity.getByRole("link", { name: `#${first.id} Seen ${stamp}` })).toBeVisible();

  // Made elsewhere while the page is open: it shows without reloading the page.
  const later = (await (await request.post("/api/tasks", { data: { title: `Later ${stamp}` } })).json()) as {
    id: number;
  };
  await expect(activity.getByRole("link", { name: `#${later.id} Later ${stamp}` })).toBeVisible({ timeout: 15_000 });
});

test("a project in the sidebar opens its views, which show its work only", async ({ page, request }) => {
  const stamp = Date.now();
  const zoned = await fixToday(page, request);
  const project = (await (
    await request.post("/api/projects", { data: { name: `Site ${stamp}`, description: "A **new** site" } })
  ).json()) as { id: number };
  await request.post("/api/tasks", {
    data: { title: `Inside ${stamp}`, project_id: project.id, type: "milestone", due: zoned(0) },
  });
  await request.post("/api/tasks", { data: { title: `Outside ${stamp}`, type: "milestone", due: zoned(0) } });
  await page.goto("/");
  const projects = page.getByRole("navigation", { name: "Projects" });
  await projects.getByRole("link", { name: new RegExp(`^Site ${stamp}`) }).click();
  // The project's link opens its Overview: what it is, in markdown.
  await expect(page).toHaveURL(new RegExp(`/projects/${project.id}$`));
  await expect(page.getByRole("tabpanel", { name: "Description" }).getByText("new")).toHaveJSProperty(
    "tagName",
    "STRONG",
  );
  await projects.getByRole("link", { name: /^Tasks\b/ }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/tasks$`));
  await expect(page.getByRole("link", { name: `Inside ${stamp}`, exact: true })).toBeVisible();
  await projects.getByRole("link", { name: "Milestones" }).click();
  await expect(page).toHaveURL(new RegExp(`/milestones\\?project=${project.id}$`));
  const ahead = page.getByRole("main");
  await expect(ahead.getByRole("link", { name: `Inside ${stamp}`, exact: true })).toBeVisible();
  await expect(ahead.getByRole("link", { name: `Outside ${stamp}`, exact: true })).toHaveCount(0);
  const crumbs = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(crumbs.getByRole("link", { name: `Site ${stamp}` })).toBeVisible();
  // Home's views are closed while the project's are open.
  await expect(page.getByRole("navigation", { name: "Home" }).getByRole("link")).toHaveCount(1);
});

test("a milestone added from a project's task list shows in its Milestones", async ({ page, request }) => {
  const stamp = Date.now();
  const project = (await (await request.post("/api/projects", { data: { name: `Plan ${stamp}` } })).json()) as {
    id: number;
  };
  await page.goto(`/projects/${project.id}/tasks`);
  await page.getByLabel("Add something else").click();
  await page.getByRole("main").getByRole("link", { name: "Milestone", exact: true }).click();
  await page.getByLabel("Title").fill(`Beta ${stamp}`);
  // Not "next week": it is not offered the day before a week starts.
  await page.getByRole("button", { name: /^Date tomorrow/ }).click();
  await page.getByRole("button", { name: "Create milestone" }).click();
  await expect(page).toHaveURL(/\/tasks\/\d+$/);
  await page
    .getByRole("navigation", { name: "Projects" })
    .getByRole("link", { name: /^Milestones/ })
    .click();
  await expect(page).toHaveURL(new RegExp(`/milestones\\?project=${project.id}$`));
  await expect(
    page.getByRole("list", { name: "Upcoming" }).getByRole("link", { name: `Beta ${stamp}`, exact: true }),
  ).toBeVisible();
});
