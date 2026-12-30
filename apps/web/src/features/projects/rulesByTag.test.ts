import { describe, expect, it } from "vitest";
import { rulesByTag } from "./rulesByTag";

describe("rulesByTag", () => {
  it.each([
    ["", ""],
    ["Sell tea.", "\n\n"],
    ["Sell tea.\n", "\n"],
    ["Sell tea.\n\n", ""],
    ["Sell tea.\n\n    ", "\n\n"],
  ])("leaves one empty line after %j", (description, gap) => {
    expect(rulesByTag(description)).toMatch(new RegExp(`^${gap}## Rules by tag\n`));
  });

  it.each(["## Rules by tag", "Tea.\n\n# rules by tag:\n- `a`: b", "### Rules by tag ###\n"])(
    "gives nothing when the section is there: %j",
    (description) => {
      expect(rulesByTag(description)).toBeNull();
    },
  );

  it("does not take a sentence for the section", () => {
    expect(rulesByTag("We have no rules by tag yet.")).not.toBeNull();
  });
});
