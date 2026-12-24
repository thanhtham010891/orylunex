import { describe, expect, it } from "vitest";
import { toggleTaskAt } from "./toggleTask";

describe("toggleTaskAt", () => {
  it("ticks and unticks the item whose marker is at the offset", () => {
    const text = "Steps:\n\n- [ ] one\n  * [x] two";
    expect(toggleTaskAt(text, 8, true)).toBe("Steps:\n\n- [x] one\n  * [x] two");
    expect(toggleTaskAt(text, 20, false)).toBe("Steps:\n\n- [ ] one\n  * [ ] two");
    expect(toggleTaskAt("1. [X] done", 0, false)).toBe("1. [ ] done");
  });

  it("changes nothing when the item is gone or already in that state", () => {
    expect(toggleTaskAt("- [x] one", 0, true)).toBeNull();
    expect(toggleTaskAt("text - [ ] one", 0, true)).toBeNull();
    expect(toggleTaskAt("- [ ] one", 2, true)).toBeNull();
  });
});
