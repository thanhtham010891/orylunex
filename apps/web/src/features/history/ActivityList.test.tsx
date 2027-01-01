import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ActivityList } from "./ActivityList";

describe("ActivityList", () => {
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    expect(await screen.findByText("Resume date reached: back to Review")).toBeTruthy();
    expect(screen.getByText("Status: In progress → Pending")).toBeTruthy();
    expect(screen.getByText(/^Resume on: none →/)).toBeTruthy();
    expect(screen.queryByText(/by an assistant/)).toBeNull();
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    const trashed = (await screen.findByText("Moved to the trash")).closest("li");
    expect(trashed?.textContent).toContain("by an assistant");
    expect(screen.getAllByText(/by an assistant/)).toHaveLength(1);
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    const shown = () => document.querySelectorAll("li[data-event-type]").length;
    await waitFor(() => expect(shown()).toBe(20));
    events = [{ ...at, id: 22 }, ...events];
    fireEvent.click(screen.getByRole("button", { name: "Show older activity (1 more)" }));
    // The next page is events 2 and 1: event 2 is shown once, so 21 events in all, event 22 coming on a refresh.
    await waitFor(() => expect(shown()).toBe(21));
    expect(calls.map((c) => c.search.get("offset"))).toEqual([null, "20"]);
  });
});

describe("ActivityList of a team", () => {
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    const comment = (await screen.findByText("Commented")).closest("li");
    expect(comment?.querySelector("strong")?.textContent).toBe("this");
    expect(comment?.textContent).toContain("by dev-bot");
    expect(screen.getByText(/^Assigned to/).textContent).toBe("Assigned to “dev-bot”");
    expect(screen.getByText(/^Unassigned/).textContent).toBe("Unassigned (was “Me”)");
    expect(screen.queryByText(/by an assistant/)).toBeNull();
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    const answered = (await screen.findByText(/^Answered/)).closest("li");
    expect(answered?.querySelector("em")?.textContent).toBe("first");
    expect(answered?.querySelector("code")?.textContent).toBe("Which");
    expect(screen.getByText("Asked a question").closest("li")?.textContent).toContain("by dev-bot");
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
    renderApp(<ActivityList task={{ id: 1 }} />);
    expect(await screen.findByText(/by Orylunex/)).toBeTruthy();
    expect(screen.getByText(/by alice/)).toBeTruthy();
  });
});
