import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, probeKey, runMutation } from "../../shared/test/render";
import { useSaveSchedule } from "./api";
import { makeSchedule } from "./testing";

describe("schedule mutations", () => {
  it("refresh the data after a failed save too", async () => {
    fakeApi({
      "PATCH /api/schedules/1": () => ({
        status: 409,
        body: { detail: "changed", code: "version_conflict", current: {} },
      }),
    });
    const { title, description, tags, priority, rule } = makeSchedule();
    const client = await runMutation(useSaveSchedule, (m) =>
      m.mutateAsync({
        base: { id: 1, version: 1 },
        data: { title, description, tags, priority, project_id: null, rule },
      }),
    );
    await waitFor(() => expect(client.getQueryState(probeKey)?.isInvalidated).toBe(true));
  });
});
