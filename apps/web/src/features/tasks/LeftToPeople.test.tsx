import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useInvalidateAll } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { LeftToPeople, NotSeen } from "./LeftToPeople";
import { makeTask } from "./testing";

const PM = { id: 3, name: "pm-bot", kind: "agent" };
const named = (id: number) => ({ id, title: `Task ${id}`, version: id });
const project = { id: 1, name: "Shop", color: "blue" as const };

function serve(left: object) {
  return fakeApi({
    "GET /api/team/left-to-people": () => ({ body: { pm: PM, total: 0, unseen: [], held: [], ...left } }),
    "POST /api/tasks/bulk": () => ({ body: [] }),
    "PATCH /api/tasks/11": () => ({ body: makeTask({ id: 11 }) }),
  });
}

describe("LeftToPeople", () => {
  it("gives the tasks nobody has to the PM, once their list was shown", async () => {
    const calls = serve({ total: 2, unseen: [named(12), named(11)] });
    renderApp(<LeftToPeople project={1} />);
    expect(await screen.findByText(/2 tasks have no assignee\. The agents do not see them\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Give to pm-bot…" }));
    const dialog = await screen.findByRole("dialog", { name: "Give 2 tasks to pm-bot?" });
    expect(within(dialog).getAllByRole("listitem")).toHaveLength(2);
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Give to pm-bot" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({
        tasks: [
          { id: 12, version: 12 },
          { id: 11, version: 11 },
        ],
        changes: { assignee_id: 3 },
      }),
    );
  });

  it("gives what was listed, not what came while the list was read", async () => {
    let unseen = [named(11)];
    const calls = fakeApi({
      "GET /api/team/left-to-people": () => ({ body: { pm: PM, total: unseen.length, unseen, held: [] } }),
      "POST /api/tasks/bulk": () => ({ status: 409, body: { detail: "Task 11 changed" } }),
    });
    const Again = () => {
      const again = useInvalidateAll();
      return <button onClick={() => void again()}>Ring</button>;
    };
    renderApp(
      <>
        <LeftToPeople project={1} />
        <Again />
      </>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Give to pm-bot…" }));
    unseen = [named(12), named(11)];
    fireEvent.click(screen.getByText("Ring"));
    expect(await screen.findByText(/2 tasks have no assignee/)).toBeTruthy();
    const dialog = screen.getByRole("dialog", { name: "Give 1 task to pm-bot?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Give to pm-bot" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ tasks: [{ id: 11, version: 11 }] }),
    );
    // Refused: nothing was given, and the button is there to try again.
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("button", { name: "Give to pm-bot…" })).toBeTruthy();
  });

  it("says how many more there are than it gives at once", async () => {
    serve({ total: 5, unseen: [named(12)] });
    renderApp(<LeftToPeople project={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Give to pm-bot…" }));
    expect(await screen.findByText(/These are the newest 1 of 5\./)).toBeTruthy();
  });

  it("names the milestones that wait for people, with three of their tasks", async () => {
    serve({ held: [{ milestone: named(20), tasks: [21, 22, 23, 24].map(named) }] });
    renderApp(<LeftToPeople project={1} />);
    expect((await screen.findByRole("link", { name: "Task 20" })).getAttribute("href")).toBe("/tasks/20");
    expect(screen.getByText(/waits only for:/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Task 23" })).toBeTruthy();
    expect(screen.queryByText("Task 24")).toBeNull();
    expect(screen.getByText("and 1 more")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows nothing while the agents leave nothing alone", async () => {
    const calls = serve({});
    renderApp(<LeftToPeople project={1} />);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(screen.queryByText("For people")).toBeNull();
  });
});

describe("NotSeen", () => {
  it("gives the task to the PM", async () => {
    const calls = serve({ total: 1, unseen: [named(11)] });
    renderApp(<NotSeen task={makeTask({ id: 11, version: 4, project })} />);
    fireEvent.click(await screen.findByRole("button", { name: "Give to pm-bot" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ assignee_id: 3, version: 4 }),
    );
  });

  it("says nothing of a task the agents see", async () => {
    const calls = serve({});
    renderApp(<NotSeen task={makeTask({ id: 11, project })} />);
    await waitFor(() => expect(calls.map((c) => c.search.get("task"))).toEqual(["11"]));
    expect(screen.queryByText(/do not see/)).toBeNull();
  });
});
