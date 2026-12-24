import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ReportsPanel } from "./ReportsPanel";

const report = (id: number) => ({
  id,
  project_id: 3,
  author: { id: 2, name: "pm-bot", kind: "agent" },
  title: `Week ${id}`,
  body: `Done: **${id} tasks**`,
  created_at: "2026-12-18T09:00:00+00:00",
});

describe("ReportsPanel", () => {
  it("shows a project's reports, newest first as the server sends them, 10 at a time", async () => {
    const all = Array.from({ length: 12 }, (_, i) => report(12 - i));
    const calls = fakeApi({
      "GET /api/projects/3/reports": ({ search }) => {
        const offset = Number(search.get("offset") ?? 0);
        return { total: all.length, body: all.slice(offset, offset + Number(search.get("limit"))) };
      },
    });
    renderApp(<ReportsPanel project={3} />);
    expect(await screen.findByRole("heading", { name: "Week 12" })).toBeTruthy();
    expect((await screen.findByText("12 tasks")).tagName).toBe("STRONG");
    expect(screen.getAllByText(/pm-bot,/)).toHaveLength(10);
    expect(screen.getByText("Showing 10 of 12")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Show more reports" }));
    expect(await screen.findByRole("heading", { name: "Week 1" })).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Show more reports" })).toBeNull());
    expect(calls.map((c) => c.search.toString())).toEqual(["limit=10", "limit=10&offset=10"]);
  });

  it("shows nothing while the project has no report", async () => {
    const calls = fakeApi({ "GET /api/projects/3/reports": () => ({ total: 0, body: [] }) });
    const { container } = renderApp(<ReportsPanel project={3} />);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(container.textContent).toBe("");
  });

  it("says when the reports could not be read", async () => {
    fakeApi({ "GET /api/projects/3/reports": () => ({ status: 500, body: { detail: "boom" } }) });
    renderApp(<ReportsPanel project={3} />);
    expect(await screen.findByRole("button", { name: /Retry/ })).toBeTruthy();
  });
});
