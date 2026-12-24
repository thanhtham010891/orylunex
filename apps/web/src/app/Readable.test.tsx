import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Readable, Wide } from "./Readable";

describe("page widths", () => {
  it("keeps pages of text and forms narrow, and a task's page as wide as the task list", () => {
    render(
      <>
        <Readable>Form</Readable>
        <Wide>Task</Wide>
      </>,
    );
    expect(screen.getByText("Form").className).toBe("max-w-[1020px]");
    expect(screen.getByText("Task").className).toBe("max-w-[1400px]");
  });
});
