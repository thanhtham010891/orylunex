import { describe, it } from "vitest";
import { expectCancelledOnChange } from "../../shared/test/cancel";
import { useTimeline } from "./api";

describe("the timeline", () => {
  it("cancels the project it no longer shows", () => expectCancelledOnChange((p) => useTimeline(p === "a" ? 1 : 2)));
});
