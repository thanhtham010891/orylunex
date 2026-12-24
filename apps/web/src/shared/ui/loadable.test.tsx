import { act, fireEvent, render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { describe, expect, it } from "vitest";
import { code, loadable } from "./loadable";

const Form = () => <input aria-label="Name" />;
const load = () => code(() => Promise.resolve({ Form }));
const show = (from: ReturnType<typeof load>) => {
  const Shown = loadable(from, (m) => m.Form);
  const ui = () => (
    <Suspense fallback={<p>Loading</p>}>
      <Shown />
    </Suspense>
  );
  const { rerender } = render(ui());
  return () => rerender(ui());
};

describe("loadable", () => {
  it("shows code that is here already at once, without its fallback", async () => {
    const from = load();
    await from.load();
    show(from);
    expect(screen.getByLabelText("Name")).toBeTruthy();
  });

  it("shows the fallback until the code comes, then keeps what is typed when shown again", async () => {
    const from = load();
    const again = show(from);
    expect(screen.getByText("Loading")).toBeTruthy();
    await act(() => from.load());
    const name = await screen.findByLabelText<HTMLInputElement>("Name");
    fireEvent.change(name, { target: { value: "Ann" } });
    again();
    expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Ann");
  });

  it("asks for the code again after a failure", async () => {
    let up = false;
    const from = code(() => (up ? Promise.resolve({ Form }) : Promise.reject(new Error("offline"))));
    await expect(from.load()).rejects.toThrow("offline");
    up = true;
    await from.load();
    expect(from.loaded()).toEqual({ Form });
  });
});
