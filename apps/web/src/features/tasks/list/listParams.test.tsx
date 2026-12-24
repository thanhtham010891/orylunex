import { renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { DEV_STATUSES } from "../../projects/testing";
import { useListParams } from "./listParams";

const at =
  (search: string) =>
  ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[`/${search}`]}>{children}</MemoryRouter>;

describe("useListParams", () => {
  it("reads the list's parameters from the URL", () => {
    const { result } = renderHook(() => useListParams(DEV_STATUSES, true), {
      wrapper: at(
        "?view=board&status=done&status_id=5&sort=due&priority=high&type=milestone,schedule&overdue=true&q=api&tag=urgent&tag=Home",
      ),
    });
    expect(result.current).toMatchObject({
      view: "board",
      status: "done",
      statusId: 5,
      sortKey: "due",
      search: {
        text: "api",
        tags: ["urgent", "home"],
        priority: "high",
        types: ["schedule", "milestone"],
        overdue: true,
      },
    });
  });

  it("starts the board of one project in the manual order, and no other view", () => {
    const sortOf = (search: string, oneOrder: boolean) =>
      renderHook(() => useListParams(undefined, oneOrder), { wrapper: at(search) }).result.current.sortKey;
    expect(sortOf("?view=board", true)).toBe("manual");
    expect(sortOf("?view=board&sort=default", true)).toBe("default");
    expect(sortOf("?view=board", false)).toBe("default");
    expect(sortOf("?view=board&sort=manual", false)).toBe("default");
    expect(sortOf("?sort=manual", true)).toBe("default");
  });

  it("falls back to the defaults for values it does not know", () => {
    const { result } = renderHook(() => useListParams(DEV_STATUSES, true), {
      wrapper: at(
        "?view=grid&status=closed&status_id=99&sort=random&priority=urgent&type=epic&overdue=late&tag=two%20words",
      ),
    });
    expect(result.current).toMatchObject({
      view: "list",
      status: "all",
      statusId: undefined,
      sortKey: "default",
      search: { text: "", tags: [], priority: undefined, types: [], overdue: false },
    });
  });
});
