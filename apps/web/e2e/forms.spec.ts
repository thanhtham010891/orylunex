import { expect } from "@playwright/test";
import { test } from "./signedIn";

// A form with unsaved changes asks before they are lost, by a link, by Back and by Forward; never after saving.
test("leaving a changed form asks first", async ({ page }) => {
  const title = page.getByRole("form", { name: "New task" }).getByLabel(/^Title/);
  const question = page.getByRole("heading", { name: "Leave without saving?" });
  const home = page.getByRole("heading", { name: "Home", level: 1 });

  await page.goto("/");
  await page.getByRole("link", { name: "Add task" }).click();
  await title.fill("Half written");

  await page
    .getByRole("navigation", { name: "Home" })
    .getByRole("link", { name: /^Schedules/ })
    .click();
  await expect(question).toBeVisible();
  await page.getByRole("button", { name: "Keep editing" }).click();
  await expect(title).toHaveValue("Half written");

  await page.goBack();
  await expect(question).toBeVisible();
  await expect(page).toHaveURL(/\/tasks\/new$/);
  await page.getByRole("button", { name: "Keep editing" }).click();
  await expect(title).toHaveValue("Half written");

  await page.goBack();
  await page.getByRole("button", { name: "Leave", exact: true }).click();
  await expect(home).toBeVisible();

  await page.goForward();
  await title.fill(`Saved ${Date.now()}`);
  await page.getByRole("button", { name: "Create task" }).click();
  await expect(page.getByText("Task created")).toBeVisible();
  await expect(page).toHaveURL(/\/tasks\/\d+$/);
  await expect(question).toBeHidden();
});

// The statuses of a project are a part of its page saved on its own: the page asks for both parts, once.
test("unsaved statuses of a project are not lost by Back or by saving the project", async ({ page, request }) => {
  const response = await request.post("/api/projects", { data: { name: `Statuses ${Date.now()}` } });
  const { id } = (await response.json()) as { id: number };
  const status = page.getByLabel("Name of status 1 in Open");
  const question = page.getByRole("heading", { name: "Leave without saving?" });

  await page.goto(`/projects/${id}`);
  await page.getByRole("navigation", { name: "Projects" }).getByRole("link", { name: "Settings" }).click();
  await status.fill("Backlog");
  await page.locator("#name").fill(`Renamed ${Date.now()}`);
  await page.goBack();
  await expect(question).toHaveCount(1);
  await page.getByRole("button", { name: "Keep editing" }).click();

  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Its statuses are not saved yet.")).toBeVisible();
  await expect(status).toHaveValue("Backlog");
  await page.goBack();
  await expect(question).toBeVisible();
  await page.getByRole("button", { name: "Keep editing" }).click();

  await page.getByRole("button", { name: "Save statuses" }).click();
  await expect(page.getByText("Statuses saved")).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/projects/${id}$`));
  await expect(question).toBeHidden();
});

test("saving the statuses of a project, then its name, is no conflict", async ({ page, request }) => {
  const response = await request.post("/api/projects", { data: { name: `Both ${Date.now()}` } });
  const { id } = (await response.json()) as { id: number };
  const name = `Both renamed ${Date.now()}`;
  await page.goto(`/projects/${id}/edit`);
  await page.locator("#name").fill(name);
  await page.getByLabel("Name of status 1 in Open").fill("Backlog");
  await page.getByRole("button", { name: "Save statuses" }).click();
  await expect(page.getByText("Statuses saved")).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name })).toBeVisible();
});

// Steps to tick are a task list in the description: a tick saves the description, and the list shows the progress.
test("ticking a step of the description saves it", async ({ page, request }) => {
  const title = `Steps ${Date.now()}`;
  const response = await request.post("/api/tasks", {
    data: { title, description: "## Plan\n\n- [x] Outline\n- [ ] Draft" },
  });
  const { id } = (await response.json()) as { id: number };

  await page.goto(`/tasks/${id}`);
  await expect(page.getByRole("heading", { name: "Plan" })).toBeVisible();
  const draft = page.getByRole("checkbox", { name: "Draft" });
  await draft.click(); // not check(): the box changes once the server has saved the text
  await expect(draft).toBeChecked();
  await page.goto(`/tasks/${id}#activity`); // as the Activity page links to a change
  await expect(page.getByRole("button", { name: "All changes" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("changed the description")).toBeVisible();
  const saved = (await (await request.get(`/api/tasks/${id}`)).json()) as { description: string; version: number };
  expect(saved).toMatchObject({ description: "## Plan\n\n- [x] Outline\n- [x] Draft", version: 2 });

  await page.goto("/");
  await expect(page.getByRole("listitem").filter({ hasText: title }).getByLabel("2 of 2 steps done")).toBeVisible();
});

test("a description mentions a task typed after #, and that task lists it", async ({ page, request }) => {
  const stamp = Date.now();
  const target = (await (await request.post("/api/tasks", { data: { title: `Target ${stamp}` } })).json()) as {
    id: number;
  };
  const source = (await (await request.post("/api/tasks", { data: { title: `Source ${stamp}` } })).json()) as {
    id: number;
  };

  await page.goto(`/tasks/${source.id}`);
  await page.getByRole("button", { name: "Edit description" }).click();
  const area = page.getByRole("combobox", { name: /Description/ });
  await area.pressSequentially(`Needs #${target.id}`);
  await expect(page.getByRole("option", { name: new RegExp(`Target ${stamp}`) })).toBeVisible();
  await area.press("Enter");
  await expect(area).toHaveValue(`Needs #${target.id} `);
  await area.press("Control+Enter");
  await expect(page.getByRole("link", { name: `#${target.id} Target ${stamp}` })).toBeVisible();

  await page.goto(`/tasks/${target.id}#links`);
  await expect(
    page.getByRole("list", { name: "Mentioned in" }).getByRole("link", { name: `Source ${stamp}` }),
  ).toBeVisible();
});

test("a comment goes into the history, which shows each change only when asked", async ({ page, request }) => {
  const { id } = (await (await request.post("/api/tasks", { data: { title: `Talk ${Date.now()}` } })).json()) as {
    id: number;
  };
  await page.goto(`/tasks/${id}`);
  const comments = page.getByRole("region", { name: "History" });
  await comments.getByLabel("Comment").fill("Ship it **today**");
  await comments.getByRole("button", { name: "Comment" }).click();
  // In the list: the text leaves the field a moment after the comment shows.
  await expect(comments.getByRole("listitem").getByText("today")).toBeVisible();

  await request.post(`/api/tasks/${id}/comments`, { data: { body: "Later" } });
  await request.patch(`/api/tasks/${id}`, { data: { priority: "high", version: 1 } });
  await page.reload();
  await expect(comments.getByText("created the task")).toBeVisible();
  await expect(comments.getByText(/^changed the priority/)).toHaveCount(0);
  await comments.getByRole("button", { name: "All changes" }).click();
  await expect(comments.getByText(/^changed the priority/)).toBeVisible();
  await page.getByRole("tab", { name: /^Attachments/ }).click();
  await expect(page).toHaveURL(new RegExp(`/tasks/${id}#attachments$`));
});

// A link to a comment scrolls to the history, also when the task is cached and its page shows at once.
test("a link to a comment scrolls to the history of a task already seen", async ({ page, request }) => {
  const title = `Long ${Date.now()}`;
  const description = Array.from({ length: 80 }, (_, i) => `Line ${i + 1}`).join("\n\n");
  const { id } = (await (await request.post("/api/tasks", { data: { title, description } })).json()) as {
    id: number;
  };
  await request.post(`/api/tasks/${id}/comments`, { data: { body: "Look here" } });
  await page.goto(`/tasks/${id}`);
  await expect(page.getByRole("heading", { name: title })).toBeVisible();

  await page.getByRole("navigation", { name: "Home" }).getByRole("link", { name: "Activity" }).click();
  await page.locator(`a[href="/tasks/${id}#comments"]`).first().click();
  await expect(page).toHaveURL(new RegExp(`/tasks/${id}#comments$`));
  await expect(page.getByRole("region", { name: "History" })).toBeInViewport();
});

test("a comment mentions a task typed after #, and shows it by its title", async ({ page, request }) => {
  const stamp = Date.now();
  const target = (await (await request.post("/api/tasks", { data: { title: `Named ${stamp}` } })).json()) as {
    id: number;
  };
  const { id } = (await (await request.post("/api/tasks", { data: { title: `Talking ${stamp}` } })).json()) as {
    id: number;
  };
  await page.goto(`/tasks/${id}`);
  const comments = page.getByRole("region", { name: "History" });
  const box = comments.getByLabel("Comment");
  await box.fill("Blocked by #");
  await box.pressSequentially(`Named ${stamp}`.slice(0, 5));
  await comments.getByRole("option", { name: new RegExp(`Named ${stamp}`) }).click();
  await expect(box).toHaveValue(`Blocked by #${target.id} `);
  await comments.getByRole("button", { name: "Comment" }).click();
  await expect(comments.getByRole("link", { name: new RegExp(`#${target.id} Named ${stamp}`) })).toBeVisible();
});

// A hint that went when its field lost the focus moved the button below it between mousedown and mouseup.
test("a click at the foot of Create task, right after typing tags, creates the task", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1100 });
  const title = `Clicked ${Date.now()}`;
  await page.goto("/tasks/new");
  await page.getByLabel(/^Title/).fill(title);
  await page.getByLabel(/^Tags/).pressSequentially("alpha");
  const box = await page.getByRole("button", { name: "Create task" }).boundingBox();
  if (!box) throw new Error("Create task is not shown");
  await page.mouse.click(box.x + 20, box.y + box.height - 4);
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
});
