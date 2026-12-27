import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../../shared/api/keys";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { AssigneeSelect } from "./AssigneeSelect";

const ACTORS = [
  { id: 1, name: "alice", kind: "human", disabled: false },
  { id: 2, name: "bob", kind: "human", disabled: true },
  { id: 3, name: "carol", kind: "human", disabled: true },
  { id: 4, name: "dev-bot", kind: "agent", disabled: false },
];

describe("AssigneeSelect", () => {
  it("offers nobody who is disabled, but the one who has the task", () => {
    fakeApi({});
    const task = { id: 1, version: 1, assignee: { id: 2, name: "bob" } };
    renderApp(<AssigneeSelect task={task as Parameters<typeof AssigneeSelect>[0]["task"]} />, {
      data: [[keys.actors, ACTORS]],
    });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Nobody", "alice", "bob", "dev-bot"]);
    expect(screen.getByLabelText<HTMLSelectElement>("Assignee").value).toBe("2");
  });

  it("offers of the agents only those that can work on the task, and the one who has it", () => {
    fakeApi({});
    const agent = (id: number, name: string) => ({ id, name, kind: "agent" });
    const actors = [...ACTORS, agent(5, "dismissed-bot"), agent(6, "had-it")];
    const task = { id: 1, version: 1, assignee: { id: 6, name: "had-it", kind: "agent" as const } };
    renderApp(<AssigneeSelect task={task} agents={[4]} />, { data: [[keys.actors, actors]] });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Nobody", "alice", "dev-bot", "had-it"]);
  });
});
