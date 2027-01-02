import { expect, type Page } from "@playwright/test";
import { test } from "./signedIn";

const LONG =
  "cd apps/server && uv run pytest tests/orders/test_payment.py tests/orders/test_refund.py --quiet --exitfirst";
const asked = (id: number, question: string) => ({
  id,
  question,
  answer: null,
  answered_at: null,
  answered_by: null,
  asked_at: `2026-12-1${id}T09:00:00+00:00`,
  asked_by: { id: 9, name: "lead-bot", kind: "agent" },
  asked_first: null,
  task: { id: id + 100_000, title: `Task ${id}`, attachments: 0 },
});
const QUESTIONS = [
  asked(1, `Which database?\n\n\`\`\`\n${LONG}\n\`\`\``),
  asked(2, `Blue? ${"Or any other colour of the many there are, ".repeat(3)}`),
];

/** Only an agent asks, so the answers of the server are given here. */
const answer = (page: Page, path: string, body: unknown) =>
  page.route(
    (url) => url.pathname === path,
    (route) =>
      route.fulfill({ json: body, headers: { "X-Total-Count": String(Array.isArray(body) ? body.length : 0) } }),
  );
const tooWide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

for (const width of [1280, 390])
  test(`an answer that is out of sight is not left without a question, ${width} px wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await answer(page, "/api/questions", QUESTIONS);
    await page.goto("/waiting");
    await page.getByRole("button", { name: /Which database/ }).click();
    await page.getByLabel("Answer to question 1").fill("Half an answer");
    expect(await tooWide(page)).toBe(0);
    if (width < 1024) await page.getByRole("button", { name: /All 2/ }).click();
    else await page.getByRole("button", { name: /Task 2/ }).click();
    await page.getByRole("link", { name: "Home", exact: true }).filter({ visible: true }).first().click();
    await expect(page.getByRole("heading", { name: "Leave without saving?" })).toBeVisible();
    await page.getByRole("button", { name: "Keep editing" }).click();
    await page.getByRole("button", { name: /Which database/ }).click();
    await expect(page.getByLabel("Answer to question 1")).toHaveValue("Half an answer");
  });

test("a phone shows who is at work, however long the command", async ({ page, request }) => {
  const made = await request.post("/api/projects", { data: { name: `At work ${Date.now()}` } });
  const { id } = (await made.json()) as { id: number };
  const now = (await (await request.get(`/api/projects/${id}/orbit`)).json()) as object;
  const sessions = [{ agent: "dev", task: null }];
  await answer(page, `/api/projects/${id}/orbit`, { ...now, installed: true, away: "", doing: "running", sessions });
  await answer(page, "/api/actors", [{ id: 9, name: "dev", kind: "agent" }]);
  await answer(page, "/api/team/sessions", [
    {
      id: "s1",
      state: "running",
      step: "lead",
      seen_at: "2026-12-11T09:00:00+00:00",
      actor_id: 9,
      task_id: null,
      project_id: id,
      heard: true,
      minutes: 3,
      doing: { text: `$ ${LONG}`, at: 0, state: "running" },
    },
  ]);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/projects/${id}/orbit`);
  await expect(page.getByText(/uv run pytest/)).toBeVisible();
  expect(await tooWide(page)).toBe(0);
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeInViewport();
});
