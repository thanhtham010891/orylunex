import { describe, expect, it } from "vitest";
import { about, byTask, counts, outcome, proposes, titled } from "./describe";
import { ALICE, makeChange, makeProposal } from "./testing";

const TASKS = [
  { id: 7, title: "Beta" },
  { id: 8, title: "Gamma" },
];

describe("the words of a proposal", () => {
  it("name the tasks it is about, but not on their own page, nor what a plan starts from", () => {
    const of = makeProposal({ tool: "shift_followers", tasks: TASKS });
    expect(proposes(of) + about(of)).toBe("lead-bot proposes to move the tasks that follow: #7 Beta and 1 more");
    expect(about(of, 7)).toBe("");
    expect(about(makeProposal({ tool: "create_plan", tasks: TASKS }))).toBe("");
  });

  it("name a page of the wiki, but not the one it would go into", () => {
    const pages = [TASKS[0], TASKS[1]].flatMap((t) => t ?? []);
    const moved = makeProposal({ tool: "write_page", why: "", pages });
    expect(proposes(moved) + about(moved)).toBe("lead-bot proposes a change of a wiki page: #7 Beta");
    expect(about(moved, 7)).toBe("");
    const trashed = makeProposal({ tool: "trash_page", why: "", pages });
    expect(titled(trashed).title).toBe("lead-bot proposes to move a wiki page to the trash: #7 Beta and 1 more");
    expect(proposes(trashed) + about(trashed, 7)).toBe(
      "lead-bot proposes to move a wiki page to the trash with the 1 page inside it",
    );
    const both = pages.map((p) => makeChange({ act: "trash_page", page: p.id, title: p.title }));
    expect(counts(byTask(both))).toBe("2 to the trash");
  });

  it("say what became of it", () => {
    const said = (fields: Parameters<typeof makeProposal>[0]) => outcome(makeProposal(fields));
    expect(said({ state: "applied", decided_by: ALICE })).toBe("Approved by alice");
    expect(said({ state: "applied" })).toBe("Done: its code is merged");
    expect(said({ state: "void", reason: "Task 7 is finished" })).toBe("Nothing was changed. Task 7 is finished");
    expect(said({ state: "waits_person" })).toBe("It no longer waits");
  });

  it("count what it changes, once there is more than one task", () => {
    const changed = makeChange({ task: 7, title: "Beta" });
    expect(counts(byTask([changed]))).toBe("");
    const all = [
      changed,
      makeChange({ act: "trash", task: 8 }),
      makeChange({ act: "team" }),
      makeChange({ act: "brief" }),
    ];
    expect(counts(byTask(all))).toBe("1 changed, 1 to the trash");
  });
});
