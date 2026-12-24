import { describe, it } from "vitest";
import { expectCancelledOnChange } from "../../shared/test/cancel";
import { useTaskPages, useTasks } from "./api";

describe("a task list whose filter changes", () => {
  it("cancels the request it no longer needs", () => expectCancelledOnChange((q) => useTasks({ q })));

  it("cancels it too when loaded page by page", () => expectCancelledOnChange((q) => useTaskPages({ q })));
});
