import { describe, expect, it } from "vitest";
import { projectConflictRows, projectInput, projectValues, validateProject } from "./projectFormValues";
import { makeProject } from "./testing";

describe("project form values", () => {
  it("start empty in indigo for a new project, or from the saved one", () => {
    expect(projectValues(null)).toEqual({ name: "", code: "", description: "", color: "indigo" });
    expect(projectValues(makeProject({ name: "A", color: "green" }))).toMatchObject({ name: "A", color: "green" });
    // The description of a saved project is edited on its page: its form neither has nor sends it.
    const saved = projectValues(makeProject({ description: "Kept" }));
    expect(saved.description).toBeUndefined();
    expect(projectInput(saved)).not.toHaveProperty("description");
  });

  it("need a name", () => {
    const values = { name: " ", code: "", description: "", color: "indigo" } as const;
    expect(validateProject(values)).toEqual({ name: "Name is required." });
    expect(validateProject({ ...values, name: "A" })).toEqual({});
  });

  it("need a code agents can use, which a saved project cannot lose", () => {
    const values = { name: "A", code: "", description: "", color: "indigo" } as const;
    expect(validateProject(values, true)).toEqual({ code: "Code is required." });
    for (const code of ["W", "9AB", "AB_C", "ABCDEFGHIJK"])
      expect(validateProject({ ...values, code }).code).toBeTruthy();
    for (const code of ["ab", "WEB-2", " web "]) expect(validateProject({ ...values, code }, true)).toEqual({});
  });

  it("leave an empty code out of what they send, and send a code upper-cased", () => {
    const values = { name: "A", code: " ", description: "", color: "indigo" } as const;
    expect(projectInput(values)).toEqual({ name: "A", description: "", color: "indigo" });
    expect(projectInput({ ...values, code: "web" })).toEqual({
      name: "A",
      code: "WEB",
      description: "",
      color: "indigo",
    });
  });

  it("list only the fields that differ in a conflict", () => {
    const theirs = makeProject({ name: "Theirs", description: "", color: "green" });
    expect(projectConflictRows({ name: "Mine", code: theirs.code, color: "green" }, theirs)).toEqual([
      { field: "Name", mine: "Mine", theirs: "Theirs" },
    ]);
  });
});
