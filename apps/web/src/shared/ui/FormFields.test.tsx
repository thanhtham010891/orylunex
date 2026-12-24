import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Field } from "./FormFields";

function show(props: Partial<Parameters<typeof Field>[0]> = {}) {
  render(
    <>
      <Field id="tags" label="Tags" hint="Separate tags with commas." {...props}>
        <input id="tags" />
      </Field>
      <button type="button">Save</button>
    </>,
  );
}

describe("Field", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows its hint once it has had the focus, and keeps it: what is below does not move under a click", () => {
    show();
    expect(screen.queryByText("Separate tags with commas.")).toBeNull();
    fireEvent.focus(screen.getByLabelText("Tags"));
    expect(screen.getByText("Separate tags with commas.")).toBeTruthy();
    fireEvent.blur(screen.getByLabelText("Tags"));
    fireEvent.focus(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Separate tags with commas.")).toBeTruthy();
  });

  it("shows a hint at once where it is asked to, or on a touch screen", () => {
    show({ showHint: true });
    expect(screen.getByText("Separate tags with commas.")).toBeTruthy();
  });

  it("shows a hint at once on a touch screen, which has no focus to wait for", () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (media) => Object.assign(new EventTarget(), { matches: media === "(pointer: coarse)", media }) as MediaQueryList,
    );
    show();
    expect(screen.getByText("Separate tags with commas.")).toBeTruthy();
  });

  it("shows an error in place of its hint, always", () => {
    show({ error: "Too many tags." });
    expect(screen.getByText("Too many tags.")).toBeTruthy();
  });
});
