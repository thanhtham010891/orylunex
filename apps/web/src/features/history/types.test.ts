import { describe, expect, it } from "vitest";
import { taskAnchor } from "./types";

describe("taskAnchor", () => {
  it("sends the conversation to Comments, the files to Attachments and the rest to Activity", () => {
    expect(["commented", "asked", "answered"].map((t) => taskAnchor(t as "commented"))).toEqual([
      "comments",
      "comments",
      "comments",
    ]);
    expect(taskAnchor("attachment_added")).toBe("attachments");
    expect(taskAnchor("attachment_deleted")).toBe("attachments");
    expect(taskAnchor("updated")).toBe("activity");
  });
});
