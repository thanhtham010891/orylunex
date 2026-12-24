import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../shared/test/render";
import { TagLink } from "./Chips";

describe("TagLink", () => {
  it("in a list, adds the tag to the list's filters", () => {
    renderApp(<TagLink tag="urgent" />, { route: "/projects/3/tasks?q=plan" });
    expect(screen.getByRole("link", { name: "Tasks tagged urgent" }).getAttribute("href")).toBe(
      "/projects/3/tasks?q=plan&tag=urgent",
    );
  });

  it("on a task's page, opens all the tasks with the tag, not those of Home", () => {
    renderApp(<TagLink tag="urgent" everywhere />, { route: "/tasks/5" });
    expect(screen.getByRole("link", { name: "Tasks tagged urgent" }).getAttribute("href")).toBe("/tasks?tag=urgent");
  });
});
