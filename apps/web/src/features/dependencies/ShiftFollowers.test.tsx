import { waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ShiftFollowers } from "./ShiftFollowers";

const move = { from: "2026-12-15", to: "2026-12-17" };

describe("ShiftFollowers", () => {
  it("is done with the move when no task follows", async () => {
    fakeApi({ "POST /api/tasks/3/followers/shift": () => ({ days: 2, tasks: [], last_due: null, plan: "p" }) });
    const onDone = vi.fn();
    renderApp(<ShiftFollowers task={{ id: 3, title: "Alone" }} move={move} onDone={onDone} />);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("is done with the move when the preview fails", async () => {
    fakeApi({ "POST /api/tasks/3/followers/shift": () => ({ status: 500, body: { detail: "boom" } }) });
    const onDone = vi.fn();
    renderApp(<ShiftFollowers task={{ id: 3, title: "Alone" }} move={move} onDone={onDone} />);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });
});
