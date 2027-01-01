import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { OrbitLog } from "./OrbitLog";
import type { LogLine, LogPage, LogRun } from "./types";

const AT = 1_798_700_000;
const RUNS: LogRun[] = [
  { id: "20261231-090000-000001", at: AT, by: "Lan" },
  { id: "20261230-090000-000001", at: AT - 86_400, by: "" },
];
const line = (place: number, text: string, over: Partial<LogLine> = {}): LogLine => ({
  place,
  at: AT + place,
  who: "",
  task: null,
  text,
  then: "",
  bad: false,
  step: false,
  failed: false,
  how: "",
  ...over,
});
const page = (lines: LogLine[], over: Partial<LogPage> = {}): LogPage => ({
  lines,
  start: 0,
  end: 1000,
  earlier: false,
  rest: false,
  ...over,
});
const LINES = [
  line(10, "starts", { who: "Lan" }),
  line(20, "$ npm test", { who: "dev", task: 12, step: true, bad: true }),
  line(30, "task 12 is stuck: setup failed", { task: 12, bad: true, then: "Comment on it" }),
];

/** `answer`: the lines of a run, by what is asked of it. */
function open(answer: (asked: URLSearchParams, run: string) => unknown, runs = RUNS, on = false) {
  const asked: string[] = [];
  const lines = (run: string) => (call: { search: URLSearchParams }) => {
    const query = call.search.toString();
    asked.push(`${run.slice(0, 8)}${query && `?${query}`}`);
    return answer(call.search, run);
  };
  fakeApi({
    "GET /api/projects/3/orbit/log": () => runs,
    ...Object.fromEntries(runs.map((r) => [`GET /api/projects/3/orbit/log/${r.id}`, lines(r.id)])),
    "GET /api/mentions": () => [{ id: 12, title: "Pay by card", status: "doing", in_trash: false }],
  });
  renderApp(<OrbitLog project={3} on={on} />);
  return asked;
}

const log = () => screen.findByRole("log");

it("shows the newest run, and says what is an error and what to do", async () => {
  open(() => page(LINES));
  const box = await log();
  expect(within(box).getByText("$ npm test").textContent).toBe("Error: $ npm test");
  expect(within(box).getByText("Comment on it")).toBeTruthy();
  expect(screen.getByLabelText<HTMLSelectElement>("Run").value).toBe(RUNS[0]?.id);
  expect(screen.getByRole("option", { name: /by Lan$/ })).toBeTruthy();
  expect(screen.getByRole("option", { name: /by itself$/ })).toBeTruthy();
});

it("folds a long step, and marks one that did not work without an error", async () => {
  const long = `$ ${"mkdir src && ".repeat(30)}true`;
  open(() => page([line(10, long, { step: true, failed: true, how: "not allowed for this teammate" })]));
  const step = within(await log()).getByRole("button", { name: long });
  expect(step.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(step);
  expect(step.getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByText("Did not work: not allowed for this teammate").className).not.toContain("danger");
  expect(screen.queryByText("Error:")).toBeNull();
});

it("shows one task by a click, only the errors, and another run", async () => {
  const asked = open((q) => page(LINES.filter((l) => !q.get("task") || l.task === 12)));
  fireEvent.click((await screen.findAllByTitle("Show only this task"))[0] as HTMLElement);
  expect(await screen.findByText("Pay by card")).toBeTruthy();
  await waitFor(() => expect(screen.queryByText("starts")).toBeNull());
  fireEvent.click(screen.getByLabelText("Errors only"));
  await waitFor(() => expect(asked.at(-1)).toBe("20261231?task=12&errors=true"));
  fireEvent.click(screen.getByRole("button", { name: "Show all tasks" }));
  await waitFor(() => expect(asked.at(-1)).toBe("20261231?errors=true"));
  fireEvent.change(screen.getByLabelText("Run"), { target: { value: RUNS[1]?.id } });
  await waitFor(() => expect(asked.at(-1)).toBe("20261230?errors=true"));
});

it("asks only for what is new, and puts earlier lines before", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const asked = open(
      (q) => {
        if (q.get("after") === "1000") return page([line(1000, "came later")], { end: 1100 });
        if (q.get("after")) return page([], { end: Number(q.get("after")) });
        if (q.get("before")) return page([line(1, "the first")], { end: 10 });
        return page(LINES, { start: 10, earlier: true });
      },
      RUNS,
      true,
    );
    await log();
    fireEvent.click(await screen.findByRole("button", { name: "Show earlier lines" }));
    expect(await screen.findByText("the first")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show earlier lines" })).toBeNull();
    await vi.advanceTimersByTimeAsync(2_100);
    expect(await screen.findByText("came later")).toBeTruthy();
    await vi.advanceTimersByTimeAsync(2_100);
    await waitFor(() => expect(asked).toContain("20261231?after=1100"));
    expect(asked.filter((a) => a === "20261231")).toHaveLength(1);
    expect(screen.getAllByText("came later")).toHaveLength(1);
    const shown = (await log()).textContent ?? "";
    expect(shown.indexOf("the first")).toBeLessThan(shown.indexOf("starts"));
  } finally {
    vi.useRealTimers();
  }
});

it("copies the lines that are shown", async () => {
  const writeText = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  try {
    open(() => page(LINES));
    await log();
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copied")).toBeTruthy();
    const [text] = writeText.mock.calls[0] as unknown as [string];
    expect(text.split("\n")).toHaveLength(4);
    expect(text).toMatch(/^Orbit, .*by Lan\n/);
    expect(text).toMatch(/dev {2}#12 {2}Error: \$ npm test/);
    expect(text).toMatch(/orbit {2}#12 {2}Error: task 12 is stuck: setup failed {2}\(Comment on it\)$/);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("shows all of the task of a red line, and keeps the keyboard in the log", async () => {
  const asked = open((q) => page(LINES.filter((l) => !q.get("errors") || l.bad)));
  await log();
  fireEvent.click(screen.getByLabelText("Errors only"));
  await waitFor(() => expect(asked.at(-1)).toBe("20261231?errors=true"));
  const box = screen.getByLabelText("Errors only");
  expect(box.isConnected && (box as HTMLInputElement).checked).toBe(true);
  fireEvent.click((await screen.findAllByTitle("Show only this task"))[0] as HTMLElement);
  await waitFor(() => expect(asked.at(-1)).toBe("20261231?task=12"));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("log")));
});

it("stays in the run that is read when another one begins", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const runs = [...RUNS];
    const later = { id: "20270101-090000-000001", at: AT + 9_000, by: "Bo" };
    fakeApi({
      "GET /api/projects/3/orbit/log": () => runs,
      [`GET /api/projects/3/orbit/log/${RUNS[0]?.id}`]: () => page(LINES),
      [`GET /api/projects/3/orbit/log/${later.id}`]: () => page([line(1, "the new one")]),
    });
    renderApp(<OrbitLog project={3} on />);
    await log();
    runs.unshift(later);
    await vi.advanceTimersByTimeAsync(2_100);
    const show = await screen.findByRole("button", { name: "Show the new run" });
    expect(screen.getByText("$ npm test")).toBeTruthy();
    fireEvent.click(show);
    expect(await screen.findByText("the new one")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show the new run" })).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it("names the day where another one begins", async () => {
  open(() => page([line(1, "today"), line(90_000, "tomorrow"), line(90_001, "tomorrow too")]));
  const texts = (await log()).textContent ?? "";
  expect(texts.match(/20\d\d/g)).toHaveLength(1);
});

it("leaves no hole when lines leave the page while earlier ones are read", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    let answerFirst = () => {};
    const slow = new Promise<void>((done) => (answerFirst = done));
    const many = (from: number, n: number) => Array.from({ length: n }, (_, i) => line(from + i, `line ${from + i}`));
    open(
      async (q) => {
        const [before, after] = [Number(q.get("before")), Number(q.get("after"))];
        if (before === 1_000) await slow;
        if (before) return page(many(before - 100, 100), { start: before - 100, end: before, earlier: true });
        if (after) return page(after === 3_000 ? many(3_000, 50) : [], { end: after === 3_000 ? 3_050 : after });
        return page(many(1_000, 2_000), { start: 1_000, end: 3_000, earlier: true });
      },
      RUNS,
      true,
    );
    await log();
    fireEvent.click(await screen.findByRole("button", { name: "Show earlier lines" }));
    await vi.advanceTimersByTimeAsync(2_100);
    await screen.findByText("line 3049");
    answerFirst();
    await screen.findByText("line 950");
    const places = [...(await log()).querySelectorAll("[data-place]")].map((e) => Number(e.getAttribute("data-place")));
    expect(places).toEqual(places.map((_, i) => (places[0] ?? 0) + i));
  } finally {
    vi.useRealTimers();
  }
});

it("says that there is nothing", async () => {
  open(() => page([]), []);
  expect(await screen.findByText(/It begins with the first start/)).toBeTruthy();
});

it("says that there are no errors", async () => {
  open(() => page([]));
  await log();
  fireEvent.click(screen.getByLabelText("Errors only"));
  expect(await screen.findByText("No errors.")).toBeTruthy();
});
