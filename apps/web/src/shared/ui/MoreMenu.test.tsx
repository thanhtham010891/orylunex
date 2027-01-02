import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MENU_ITEM, MoreMenu } from "./MoreMenu";

function show() {
  render(
    <>
      <MoreMenu>
        <button type="button" className={MENU_ITEM}>
          Delete
        </button>
      </MoreMenu>
      <button type="button">Elsewhere</button>
      <dialog>A question</dialog>
    </>,
  );
  const summary = screen.getByLabelText("More actions");
  const menu = summary.closest("details") as HTMLDetailsElement;
  fireEvent.click(summary);
  return menu;
}

describe("MoreMenu", () => {
  it("opens from its button", () => {
    expect(show().open).toBe(true);
  });

  it("closes when the focus leaves it, so it does not stay over the page", () => {
    const menu = show();
    fireEvent.blur(screen.getByRole("button", { name: "Delete" }), {
      relatedTarget: screen.getByRole("button", { name: "Elsewhere" }),
    });
    expect(menu.open).toBe(false);
  });

  it("stays open while an item is pressed that takes no focus, as in Safari", () => {
    const menu = show();
    fireEvent.blur(screen.getByLabelText("More actions"), { relatedTarget: null });
    expect(menu.open).toBe(true);
  });

  it("stays open under a dialog one of its items opened, so the focus comes back to that item", () => {
    const menu = show();
    const dialog = document.querySelector("dialog") as HTMLDialogElement;
    dialog.setAttribute("open", "");
    // Escape closes the dialog, not the menu behind it.
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.blur(screen.getByRole("button", { name: "Delete" }), { relatedTarget: dialog });
    expect(menu.open).toBe(true);
    dialog.removeAttribute("open");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(menu.open).toBe(false);
  });

  it("closes at a click elsewhere", () => {
    const menu = show();
    fireEvent.pointerDown(screen.getByRole("button", { name: "Delete" }));
    expect(menu.open).toBe(true);
    fireEvent.pointerDown(document.body);
    expect(menu.open).toBe(false);
  });
});
