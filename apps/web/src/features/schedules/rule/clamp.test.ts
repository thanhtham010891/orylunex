import { describe, expect, it } from "vitest";
import { clamp } from "./clamp";

describe("clamp", () => {
  it("keeps a whole number within its bounds", () => {
    expect([clamp("7", 365), clamp("400", 365), clamp("0", 365), clamp("", 365), clamp("x", 365)]).toEqual([
      7, 365, 1, 1, 1,
    ]);
    expect(clamp("0", 365, 0)).toBe(0);
  });

  it("rounds a fraction: the server takes whole numbers only", () => {
    expect([clamp("1.5", 365), clamp("2.4", 365), clamp("0.4", 365)]).toEqual([2, 2, 1]);
  });
});
