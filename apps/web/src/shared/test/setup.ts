/** Vitest setup: what jsdom lacks, and a clean page between tests. */
import { cleanup, configure } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// jsdom has <dialog> but not its modal methods.
if (typeof HTMLDialogElement.prototype.showModal !== "function")
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
if (typeof HTMLDialogElement.prototype.close !== "function")
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };

// jsdom has no matchMedia: the system prefers the light theme, and no media query matches.
if (typeof window.matchMedia !== "function")
  window.matchMedia = (media) => Object.assign(new EventTarget(), { matches: false, media }) as MediaQueryList;

// jsdom has no layout, so nothing ever resizes.
if (typeof globalThis.ResizeObserver !== "function")
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };

// jsdom makes no object URLs.
if (typeof URL.createObjectURL !== "function") {
  URL.createObjectURL = () => "blob:test";
  URL.revokeObjectURL = () => undefined;
}

// How long `findBy` and `waitFor` wait at most: a page loads its parts when they are needed, and with a test on every
// processor that can take more than the usual second.
configure({ asyncUtilTimeout: 5_000 });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
