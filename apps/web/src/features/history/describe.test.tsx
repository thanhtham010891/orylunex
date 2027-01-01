import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { TaskHistory } from "./TaskHistory";

/** The entry that has this text. */
const entry = async (text: string | RegExp) => (await screen.findByText(text)).closest("li")?.textContent;

describe("the history of a task", () => {
  it("tells a return on the resume date apart from a change by hand", async () => {
    const event = (id: number, changes: object) => ({
      id,
      task_id: 1,
      created_at: "2026-12-10T00:00:00+00:00",
      via: null,
      type: "updated",
      changes,
    });
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 2,
        body: [
          event(2, {
            resumed: true,
            status: { from: "pending", to: "in_progress" },
            status_name: { from: { id: 3, name: "On hold" }, to: { id: 5, name: "Review" } },
          }),
          event(1, { status: { from: "in_progress", to: "pending" }, resume_on: { from: null, to: "2026-12-20" } }),
        ],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    expect(await entry(/^moved it back/)).toMatch(/^Somebody moved it back to Review, as its resume date came · /);
    expect(await entry(/^moved it from/)).toMatch(/moved it from In progress to Pending, set the resume date: none → /);
  });

  it("marks what was done through an assistant", async () => {
    const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00" };
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 2,
        body: [
          { ...at, id: 2, via: "assistant", type: "trashed", changes: {} },
          { ...at, id: 1, via: null, type: "created", changes: { title: "T" } },
        ],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    expect(await entry("moved it to the trash")).toMatch(/^an assistant /i);
    expect(await entry("created the task")).toMatch(/^Somebody /);
  });

  it("shows each event once when events were added between two pages", async () => {
    const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00", via: null, type: "trashed", changes: {} };
    // Newest first, 20 a page. Events 21 to 2 are shown; then an assistant adds event 22, so the next page starts
    // with event 2 again.
    let events = Array.from({ length: 21 }, (_, i) => ({ ...at, id: 21 - i }));
    const calls = fakeApi({
      "GET /api/tasks/1/history": ({ search }) => {
        const from = Number(search.get("offset") ?? 0);
        return { total: events.length, body: events.slice(from, from + Number(search.get("limit"))) };
      },
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const shown = () => document.querySelectorAll("li[data-event-type]").length;
    await waitFor(() => expect(shown()).toBe(20));
    events = [{ ...at, id: 22 }, ...events];
    fireEvent.click(screen.getByRole("button", { name: "Show older (1 more)" }));
    // The next page is events 2 and 1: event 2 is shown once, so 21 events in all, event 22 coming on a refresh.
    await waitFor(() => expect(shown()).toBe(21));
    const pages = calls.filter((c) => c.path === "/api/tasks/1/history");
    expect(pages.map((c) => c.search.get("offset"))).toEqual([null, "20"]);
  });
});

describe("the history of a task of a team", () => {
  const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00", via: "assistant" };
  const bot = { id: 2, name: "dev-bot", kind: "agent" };

  it("names the agent, shows comments and who a task was assigned to", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 3,
        body: [
          { ...at, id: 3, actor: bot, type: "commented", changes: { body: "Done **this**" } },
          { ...at, id: 2, actor: bot, type: "updated", changes: { assignee: { from: null, to: bot } } },
          {
            ...at,
            id: 1,
            via: null,
            actor: null,
            type: "updated",
            changes: { assignee: { from: { id: 1, name: "Me", kind: "human" }, to: null } },
          },
        ],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    expect((await screen.findByText("this")).tagName).toBe("STRONG");
    expect(await entry("this")).toMatch(/dev-bot\s*commented, /);
    expect(await entry(/^gave it to/)).toMatch(/^dev-bot gave it to dev-bot · /);
    expect(await entry(/^took it from/)).toMatch(/^Somebody took it from Me · /);
  });

  it("shows a question and its answer", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 2,
        body: [
          {
            ...at,
            id: 2,
            via: null,
            actor: null,
            type: "answered",
            changes: { question_id: 1, question: "`Which`?", answer: "The *first*" },
          },
          { ...at, id: 1, actor: bot, type: "asked", changes: { question_id: 1, question: "Which?" } },
        ],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const answered = (await screen.findByText(/^answered/)).closest("li");
    expect(answered?.querySelector("em")?.textContent).toBe("first");
    expect(answered?.querySelector("code")?.textContent).toBe("Which");
    expect(await entry(/^asked/)).toContain("dev-bot");
  });

  it("names Orylunex for what the scheduler did", async () => {
    const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00", type: "created", changes: {} };
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 2,
        body: [
          { ...at, id: 2, via: "scheduler", actor: null },
          { ...at, id: 1, via: null, actor: { id: 1, name: "alice" } },
        ],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const made = (await screen.findAllByText("created the task")).map((line) => line.closest("li")?.textContent);
    expect(made).toEqual([expect.stringMatching(/^Orylunex /), expect.stringMatching(/^alice /)]);
  });
});
