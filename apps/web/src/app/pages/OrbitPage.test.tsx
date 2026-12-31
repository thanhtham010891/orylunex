import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { makeSession } from "../../features/account/testing";
import { makeProject } from "../../features/projects/testing";
import { keys } from "../../shared/api/keys";
import { makeOrbit } from "../../features/orbit/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { OrbitPage } from "./OrbitPage";

const PATH = "/api/projects/1/orbit/configuration";
const TEXT = 'repository = "/work/shop"\nbase_branch = "main"\n';
const NONE = {
  text: "",
  version: 0,
  updated_at: null,
  updated_by: null,
  problems: [],
  suggestions: [],
  example: "# an example\n",
};
const SAVED = {
  ...NONE,
  text: TEXT,
  version: 1,
  updated_at: "2026-12-31T09:00:00+00:00",
  updated_by: { id: 1, name: "Lan", kind: "human" },
  suggestions: [{ text: "Without check, the team cannot run your tests.", key: "check", line: null }],
};

function open(put: (body: { text: string; version: number }) => unknown, first: object = NONE, access?: "member") {
  let now = first;
  const calls = fakeApi({
    "GET /api/projects/1": () => makeProject(),
    "GET /api/projects/1/orbit": () => makeOrbit(),
    [`GET ${PATH}`]: () => now,
    [`PUT ${PATH}`]: ({ body }) => {
      const reply = put(body as { text: string; version: number });
      if (!(reply as { status?: number }).status) now = reply as object;
      return reply;
    },
  });
  renderApp(<OrbitPage />, {
    route: "/projects/1/orbit#configuration",
    path: "/projects/:projectId/orbit",
    data: access ? [[keys.session, makeSession({ access })]] : [],
  });
  return calls;
}

const field = () => screen.findByLabelText<HTMLTextAreaElement>("orbit.toml");
const write = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("the configuration of orbit", () => {
  it("starts from an example, is saved word for word, and says who saved it", async () => {
    const calls = open(({ text }) => ({ ...SAVED, text }));
    await field();
    press("Start from an example");
    expect((await field()).value).toBe("# an example\n");
    expect(document.activeElement).toBe(await field());
    write(await field(), TEXT);
    press("Save");
    expect(await screen.findByText("Configuration saved")).toBeTruthy();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ text: TEXT, version: 0 });
    expect(await screen.findByText(/^Saved .* by Lan$/)).toBeTruthy();
    expect(screen.getByText(/Without check/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start from an example" })).toBeNull();
  });

  it("says what is wrong, leads to its line, and keeps what was typed", async () => {
    const problems = [
      { text: "This is true or false", key: "sandbox", line: 3 },
      { text: "This is missing", key: "base_branch", line: null },
    ];
    open(() => ({ status: 422, body: { detail: "x", code: "orbit_configuration", problems } }), SAVED);
    const typed = `${TEXT}sandbox = 1\n`;
    write(await field(), typed);
    press("Save");
    const said = within(await screen.findByRole("alert"));
    expect(said.getByText("base_branch")).toBeTruthy();
    fireEvent.click(said.getByRole("button", { name: "Line 3" }));
    const el = await field();
    expect(document.activeElement).toBe(el);
    expect(typed.slice(el.selectionStart, el.selectionEnd)).toBe("sandbox = 1");
    expect(el.value).toBe(typed);
  });

  it("shows the lines two admins would lose, and saves over the other one only when asked", async () => {
    const theirs = { ...SAVED, text: `${TEXT}check = "npm test"\n`, version: 2 };
    const calls = open(
      ({ text, version }) =>
        version === 1
          ? { status: 409, body: { detail: "x", code: "version_conflict", current: theirs } }
          : { ...SAVED, text, version: 3 },
      SAVED,
    );
    write(await field(), `${TEXT}localhost = true\n`);
    press("Save");
    const dialog = within(await screen.findByTestId("conflict-dialog"));
    expect(await dialog.findByText("localhost = true")).toBeTruthy();
    expect(dialog.getByText('check = "npm test"')).toBeTruthy();
    fireEvent.click(dialog.getByText("Keep my changes"));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PUT").at(-1)?.body).toEqual({
        text: `${TEXT}localhost = true\n`,
        version: 2,
      }),
    );
  });

  const refusal = (line: number) => ({
    status: 422,
    body: { code: "orbit_configuration", problems: [{ text: "There is no such key", key: "chek", line }] },
  });
  const selected = (el: HTMLTextAreaElement) => el.value.slice(el.selectionStart, el.selectionEnd);

  it("leads to the line where it is now, and to none once that was corrected", async () => {
    open(() => refusal(3), SAVED);
    write(await field(), `${TEXT}chek = 1\n`);
    press("Save");
    await screen.findByText(/Not saved/);
    write(await field(), `# one\n# two\n${TEXT}chek = 1\n`);
    press("Line 5");
    expect(selected(await field())).toBe("chek = 1");
    write(await field(), `# one\n${TEXT}check = 1\n`);
    expect(screen.queryByRole("button", { name: /^Line/ })).toBeNull();
    expect(screen.getByText(/Changed since/)).toBeTruthy();
    write(await field(), TEXT); // as it is saved
    expect(screen.queryByText(/Not saved/)).toBeNull();
    write(await field(), `${TEXT}#`);
    expect(screen.queryByText(/Not saved/)).toBeNull();
  });

  it("leads to the right line of a text with the line ends of Windows", async () => {
    const problems = [{ text: "There is no such key", key: "old", line: 3 }];
    open(() => SAVED, { ...SAVED, text: "a = 1\r\nb = 2\r\nold = 3\r\n", problems });
    await field();
    press("Line 3");
    expect(selected(await field())).toBe("old = 3");
  });

  it("shows only what the last save was refused for, and nothing of it once saved", async () => {
    const replies = [refusal(3), { status: 500, body: { detail: "x" } }, refusal(3), null];
    open(({ text }) => replies.shift() ?? { ...SAVED, text, version: 2 }, SAVED);
    write(await field(), `${TEXT}chek = 1\n`);
    press("Save");
    expect(await screen.findByText(/Not saved/)).toBeTruthy();
    expect(screen.queryByText(/Suggestions/)).toBeNull();
    press("Save");
    await waitFor(() => expect(screen.queryByText(/Not saved/)).toBeNull());
    press("Save");
    expect(await screen.findByText(/Not saved/)).toBeTruthy();
    write(await field(), `${TEXT}check = 1\n`);
    press("Save");
    expect(await screen.findByText("Configuration saved")).toBeTruthy();
    expect(screen.queryByText(/Not saved/)).toBeNull();
    expect(screen.getByText(/Suggestions/)).toBeTruthy();
  });

  it("forgets a refusal with the text it was about, when the latest version is taken", async () => {
    const theirs = { ...SAVED, text: `${TEXT}# theirs\n`, version: 2 };
    const replies = [refusal(3), { status: 409, body: { code: "version_conflict", current: theirs } }];
    open(() => replies.shift(), SAVED);
    write(await field(), `${TEXT}chek = 1\n`);
    press("Save");
    await screen.findByText(/Not saved/);
    press("Save");
    fireEvent.click(within(await screen.findByTestId("conflict-dialog")).getByText("Use latest version"));
    await waitFor(async () => expect((await field()).value).toBe(theirs.text));
    expect(screen.queryByText(/Not saved/)).toBeNull();
  });

  it("sends one save for two clicks", async () => {
    const calls = open(({ text }) => ({ ...SAVED, text, version: 2 }), SAVED);
    const answer = fetch;
    const asked: (() => void)[] = [];
    vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => {
      if (init?.method === "PUT") await new Promise<void>((resolve) => asked.push(resolve));
      return answer(input, init);
    });
    write(await field(), `${TEXT}#\n`);
    const form = screen.getByRole("form", { name: "Orbit configuration" });
    fireEvent.submit(form);
    await screen.findByRole("button", { name: "Saving…" });
    fireEvent.submit(form);
    asked.forEach((finish) => finish());
    expect(await screen.findByText("Configuration saved")).toBeTruthy();
    expect(asked).toHaveLength(1);
    expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);
  });

  it("names what this version no longer takes in a text that was saved", async () => {
    open(() => SAVED, { ...SAVED, problems: [{ text: "There is no such key", key: "old", line: 1 }] });
    expect(within(await screen.findByRole("alert")).getByText("old")).toBeTruthy();
  });

  it("is not a member's to see: they read the state, and the server is not asked for it", async () => {
    const calls = open(() => SAVED, SAVED, "member");
    expect(await screen.findByText("Off")).toBeTruthy();
    expect(screen.queryByRole("tab")).toBeNull();
    expect(calls.map((c) => c.path)).not.toContain(PATH);
  });
});
