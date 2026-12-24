import { screen, waitFor } from "@testing-library/react";
import { keys } from "../../shared/api/keys";
import { describe, expect, it } from "vitest";
import { fakeApi, probeKey, renderApp, runMutation } from "../../shared/test/render";
import { useLoadedTask, useSaveTask, useTaskPages } from "./api";
import { makeTask } from "./testing";

describe("task mutations", () => {
  it("refresh the data after a failed save too", async () => {
    fakeApi({
      "PATCH /api/tasks/1": () => ({ status: 409, body: { detail: "changed", code: "version_conflict", current: {} } }),
    });
    const client = await runMutation(useSaveTask, (m) =>
      m.mutateAsync({
        base: { id: 1, version: 1 },
        data: {
          title: "A",
          description: "",
          priority: "medium",
          due: null,
          tags: [],
          project_id: null,
          start_date: null,
          start_time: null,
          due_time: null,
        },
      }),
    );
    await waitFor(() => expect(client.getQueryState(probeKey)?.isInvalidated).toBe(true));
  });
});

describe("useLoadedTask", () => {
  it("finds a task in the lists on screen only: one left earlier keeps old versions", async () => {
    fakeApi({ "GET /api/tasks": () => ({ body: [makeTask({ id: 1, version: 2 })], total: 1 }) });
    let find: ReturnType<typeof useLoadedTask> = () => undefined;
    function Shown() {
      const list = useTaskPages({ project: 7 });
      find = useLoadedTask();
      return <p>{list.tasks.length ? "loaded" : "loading"}</p>;
    }
    const page = (version: number) => ({
      pages: [{ items: [makeTask({ id: 1, version })], total: 1 }],
      pageParams: [0],
    });
    // A list seen before, at version 9 then, no longer on screen.
    renderApp(<Shown />, { data: [[keys.taskPages({ project: 8, limit: 50 }), page(9)]] });
    await screen.findByText("loaded");
    expect(find(1)?.version).toBe(2);
    expect(find(2)).toBeUndefined();
  });
});
