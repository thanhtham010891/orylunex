import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { TimeZoneField } from "./TimeZoneField";

const sent = vi.fn();

function Form() {
  const [zone, setZone] = useState("Asia/Ho_Chi_Minh");
  return (
    <form onSubmit={sent}>
      <label htmlFor="zone">Time zone</label>
      <TimeZoneField id="zone" value={zone} onChange={setZone} />
      <output data-testid="zone">{zone}</output>
    </form>
  );
}

const field = () => screen.getByLabelText<HTMLInputElement>("Time zone");
const type = (value: string) => fireEvent.change(field(), { target: { value } });
const options = () => screen.queryAllByRole("option").map((o) => o.textContent);

it("shows the zone, and all of them only once it is opened", () => {
  render(<Form />);
  expect(field().value).toBe("Asia/Ho Chi Minh");
  expect(options()).toEqual([]);
  fireEvent.click(field());
  expect(options().length).toBeGreaterThan(100);
  expect(screen.getByRole("option", { selected: true }).textContent).toBe("Asia/Ho Chi Minh");
  fireEvent.blur(field());
  expect(options()).toEqual([]);
});

it("finds a zone by the words typed, and takes the one that is pressed", () => {
  render(<Form />);
  fireEvent.click(field());
  type("york");
  expect(options()).toEqual(["America/New York"]);
  fireEvent.mouseDown(screen.getByRole("option"));
  expect(screen.getByTestId("zone").textContent).toBe("America/New_York");
  expect(field().value).toBe("America/New York");
  type("nowhere");
  expect(options()).toEqual([]);
  expect(screen.getAllByText("No time zone has this name")).toBeTruthy();
});

it("is used by the keyboard alone, without sending the form", () => {
  render(<Form />);
  fireEvent.keyDown(field(), { key: "ArrowDown" });
  type("europe/p");
  const [first, second] = options();
  fireEvent.keyDown(field(), { key: "ArrowDown" });
  const active = document.getElementById(field().getAttribute("aria-activedescendant") ?? "");
  expect(active?.textContent).toBe(second);
  fireEvent.keyDown(field(), { key: "ArrowUp" });
  expect(fireEvent.keyDown(field(), { key: "Enter" })).toBe(false);
  expect(screen.getByTestId("zone").textContent).toBe(first?.replaceAll(" ", "_"));
  expect(sent).not.toHaveBeenCalled();
});

it("keeps the zone on Escape", () => {
  render(<Form />);
  fireEvent.click(field());
  type("paris");
  fireEvent.keyDown(field(), { key: "Escape" });
  expect(field().value).toBe("Asia/Ho Chi Minh");
  expect(screen.getByTestId("zone").textContent).toBe("Asia/Ho_Chi_Minh");
});

it("keeps the zone when the text is erased, then Enter pressed", () => {
  render(<Form />);
  type("p");
  type("");
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(screen.getByTestId("zone").textContent).toBe("Asia/Ho_Chi_Minh");
});

it("finds zones by their name of today and by the old one", () => {
  render(<Form />);
  const first = (name: string) => {
    type(name);
    return options();
  };
  expect(first("kolkata")).toEqual(["Asia/Kolkata"]);
  expect(first("calcutta")).toEqual(["Asia/Kolkata"]);
  expect(first("utc")).toEqual(["UTC"]);
});

it("takes a name typed in full when the person goes on, not a part of one", () => {
  render(<Form />);
  type("york");
  fireEvent.blur(field());
  expect(screen.getByTestId("zone").textContent).toBe("Asia/Ho_Chi_Minh");
  type("europe/paris");
  fireEvent.blur(field());
  expect(screen.getByTestId("zone").textContent).toBe("Europe/Paris");
});
