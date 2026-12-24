import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, probeKey, runMutation } from "../../shared/test/render";
import { useDeleteProject, useSaveProject, useSetProjectStatuses } from "./api";

const conflict = () => ({ status: 409, body: { detail: "changed", code: "version_conflict", current: {} } });

describe("project mutations", () => {
  it("refresh the data after a failure too", async () => {
    fakeApi({
      "PATCH /api/projects/1": conflict,
      "DELETE /api/projects/1": conflict,
      "PUT /api/projects/1/statuses": conflict,
    });
    const runs = [
      () =>
        runMutation(useSaveProject, (m) =>
          m.mutateAsync({ base: { id: 1, version: 1 }, data: { name: "A", description: "", color: "indigo" } }),
        ),
      () => runMutation(useDeleteProject, (m) => m.mutateAsync(1)),
      () => runMutation(useSetProjectStatuses, (m) => m.mutateAsync({ id: 1, version: 1, statuses: [] })),
    ];
    for (const run of runs) {
      const client = await run();
      await waitFor(() => expect(client.getQueryState(probeKey)?.isInvalidated).toBe(true));
    }
  });
});
