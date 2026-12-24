import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../shared/test/render";
import { AddTaskButton } from "./AddTaskButton";

describe("AddTaskButton", () => {
  it("adds a task, or from its menu a milestone or a schedule, in the project", () => {
    renderApp(<AddTaskButton project={3} />);
    expect(screen.getByRole("link", { name: "Add task" }).getAttribute("href")).toBe("/tasks/new?project=3");
    fireEvent.click(screen.getByLabelText("Add something else"));
    expect(screen.getByRole("link", { name: "Milestone" }).getAttribute("href")).toBe(
      "/tasks/new?type=milestone&project=3",
    );
    expect(screen.getByRole("link", { name: "Schedule" }).getAttribute("href")).toBe("/schedules/new?project=3");
  });

  it("in Home, adds them without a project", () => {
    renderApp(<AddTaskButton />);
    expect(screen.getByRole("link", { name: "Add task" }).getAttribute("href")).toBe("/tasks/new");
    expect(screen.getByRole("link", { name: "Milestone", hidden: true }).getAttribute("href")).toBe(
      "/tasks/new?type=milestone",
    );
    expect(screen.getByRole("link", { name: "Schedule", hidden: true }).getAttribute("href")).toBe("/schedules/new");
  });
});
