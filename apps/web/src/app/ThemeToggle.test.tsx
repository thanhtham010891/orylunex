import { readFileSync } from "node:fs";
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../shared/test/render";
import { ThemeToggle } from "./ThemeToggle";

const shown = () => document.documentElement.dataset.theme;
const stored = () => localStorage.getItem("orylunex-theme");

/** The system's preference; returns a function that changes it. */
function system(dark: boolean) {
  const query = Object.assign(new EventTarget(), { matches: dark });
  vi.stubGlobal("matchMedia", () => query);
  return (next: boolean) => {
    query.matches = next;
    act(() => void query.dispatchEvent(new Event("change")));
  };
}

/** Runs the script of index.html that sets the theme before the first paint. */
function boot() {
  const source = /<script>([\s\S]*?)<\/script>/.exec(readFileSync("index.html", "utf8"))?.[1];
  // Indirect eval: the code runs in the global scope, with the globals the tests replace, as an inline script would.
  (0, eval)(source ?? "");
}

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});
afterEach(() => localStorage.clear());

describe("the theme", () => {
  it("follows the system until the user picks the other one", () => {
    const prefer = system(false);
    boot();
    renderApp(<ThemeToggle />);
    prefer(true);
    expect(shown()).toBe("dark");
    prefer(false);
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect([shown(), stored()]).toEqual(["dark", "dark"]);
    prefer(true);
    prefer(false);
    expect(shown()).toBe("dark");
  });

  it("follows the system again once the user picks the system's theme", () => {
    const prefer = system(false);
    localStorage.setItem("orylunex-theme", "dark");
    boot();
    renderApp(<ThemeToggle />);
    fireEvent.click(screen.getByRole("button", { name: "Switch to light theme" }));
    expect([shown(), stored()]).toEqual(["light", null]);
    prefer(true);
    expect(shown()).toBe("dark");
  });

  it("is set before the first paint: the stored choice, else the system's", () => {
    system(true);
    boot();
    expect(shown()).toBe("dark");
    localStorage.setItem("orylunex-theme", "light");
    boot();
    expect(shown()).toBe("light");
  });

  it("still switches when the browser blocks storage", () => {
    system(false);
    const blocked = () => {
      throw new DOMException("denied", "SecurityError");
    };
    vi.stubGlobal("localStorage", { getItem: blocked, setItem: blocked, removeItem: blocked });
    boot();
    renderApp(<ThemeToggle />);
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect(shown()).toBe("dark");
    vi.unstubAllGlobals();
  });
});
