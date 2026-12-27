import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ProjectProposals, TaskProposalLine, TaskProposals } from "./ProposalLists";
import { makeDetail, makeProposal } from "./testing";

describe("a proposal on the page of its task", () => {
  it("is named under the status, for whom it waits, and shown below; an agreed one only waits for its merge", async () => {
    const of = makeProposal({
      tool: "update_tasks",
      state: "waits_merge",
      waits_for: "the merge",
      tasks: [{ id: 7, title: "Beta" }],
    });
    const calls = fakeApi({
      "GET /api/proposals": () => [of, makeProposal({ id: 2 })],
      "GET /api/proposals/1": () => makeDetail(of),
      "GET /api/proposals/2": () => makeDetail(makeProposal({ id: 2 })),
    });
    renderApp(
      <>
        <TaskProposalLine task={7} />
        <TaskProposals task={7} />
      </>,
      { route: "/tasks/7" },
    );
    const line = await screen.findByRole("link", { name: "lead-bot finishes #7: waits for the merge, and 1 more" });
    expect(line.getAttribute("href")).toBe("/tasks/7#task-proposals");
    expect(calls[0]?.search.get("task")).toBe("7");
    expect(screen.getByRole("heading", { name: "Proposals" })).toBeTruthy();
    const card = screen.getByRole("listitem", { name: "lead-bot finishes #7" });
    expect(within(card).queryByRole("button", { name: "Approve" })).toBeNull();
    expect(within(card).getByRole("button", { name: "Send back" })).toBeTruthy();
  });

  it("shows nothing without one, and says when they could not be read", async () => {
    const calls = fakeApi({ "GET /api/proposals": () => [] });
    const { unmount } = renderApp(<TaskProposals task={7} />);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(screen.queryByRole("heading")).toBeNull();
    unmount();
    fakeApi({ "GET /api/proposals": () => ({ status: 500, body: {} }) });
    renderApp(<TaskProposals task={7} />);
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
  });
});

describe("the proposals in a project's settings", () => {
  it("are all that wait, whoever for; nothing is said without one", async () => {
    let waiting = [makeProposal()];
    const calls = fakeApi({
      "GET /api/proposals": () => waiting,
      "GET /api/proposals/1": () => makeDetail(makeProposal()),
    });
    const { unmount } = renderApp(<ProjectProposals project={3} />);
    expect(await screen.findByRole("heading", { name: "Waiting proposals" })).toBeTruthy();
    expect(calls[0]?.search.toString()).toBe("project=3");
    unmount();
    waiting = [];
    renderApp(<ProjectProposals project={3} />);
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/proposals")).toHaveLength(2));
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("say when they could not be read", async () => {
    fakeApi({ "GET /api/proposals": () => ({ status: 500, body: {} }) });
    renderApp(<ProjectProposals project={3} />);
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
  });
});
