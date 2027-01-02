import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../shared/api/keys";
import { nowMs } from "../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../shared/test/render";
import { useOrbit } from "./api";
import { LeftBehind } from "./CodeElsewhere";
import { OrbitNow } from "./OrbitNow";
import { makeOrbit, makeOrbitCode } from "./testing";
import type { Orbit } from "./types";
import { quoted } from "./words";

const PATH = "/api/projects/1/orbit";
const WORKING = [
  { agent: "lead-1", task: null },
  { agent: "dev-1", task: 12 },
];

function Shown({ admin }: { admin: boolean }) {
  const { data } = useOrbit(1, { watched: false });
  return data ? <OrbitNow project={1} orbit={data} admin={admin} /> : null;
}

/** Shows an orbit; each command is answered with the state `after` gives. */
function show(
  over: Partial<Orbit>,
  { admin = true, after }: { admin?: boolean; after?: (path: string) => unknown } = {},
) {
  const answer = ({ path }: { path: string }) => after?.(path) ?? makeOrbit(over);
  const calls = fakeApi({
    [`GET ${PATH}`]: () => makeOrbit(over),
    ...Object.fromEntries(
      ["start", "restart", "stop", "force-stop", "fetch"].map((name) => [`POST ${PATH}/${name}`, answer]),
    ),
    "GET /api/mentions": () => [{ id: 12, title: "Pay by card", status: "doing", in_trash: false }],
  });
  renderApp(<Shown admin={admin} />, { data: [[keys.orbit(1), makeOrbit(over)]] });
  return () => calls.filter((c) => c.method === "POST").map((c) => [c.path.slice(PATH.length + 1), c.body]);
}
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const buttons = () => screen.queryAllByRole("button").map((b) => b.textContent);
const used = () =>
  within(screen.getByRole("region", { name: "Claude account" }))
    .getAllByRole("listitem")
    .map((li) => li.textContent);
const inSeconds = (n: number) => Math.floor(nowMs() / 1000) + n;

describe("what orbit does now", () => {
  it.each<[string, Partial<Orbit>, string[]]>([
    ["Off", {}, ["Start"]],
    ["Not set up", { missing: "pm" }, ["Start"]],
    ["Starting", { doing: "starting", step: "login" }, ["Cancel"]],
    ["Working", { doing: "running", sessions: WORKING }, ["Stop", "Force stop…"]],
    ["Waiting", { doing: "waiting", waits: "Claude does not answer" }, ["Stop", "Force stop…"]],
    ["Starts again by itself", { doing: "restarting", waits: "server" }, ["Stop"]],
    ["Stopping", { doing: "stopping", until: inSeconds(20), sessions: WORKING }, ["Force stop"]],
    ["Force stopping", { doing: "forcing" }, ["Force stop"]],
    ["Stopped", { reason: "login" }, ["Start"]],
  ])("%s: its buttons are an admin's, and nobody else has one", (title, over, expected) => {
    show(over);
    expect(screen.getByText(title)).toBeTruthy();
    expect(buttons().filter((b) => b !== "Cancel" || title === "Starting")).toEqual(expected);
  });

  it("leads an admin to its questions, and tells others that they wait", () => {
    show({ doing: "waiting", asks: 2 });
    expect(screen.getByRole("link", { name: "Answer" }).getAttribute("href")).toBe("/waiting?project=1");
    show({ doing: "waiting", asks: 1 }, { admin: false });
    expect(screen.getByText("1 question of orbit waits for an admin.")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Answer" })).toHaveLength(1);
  });

  it.each<Partial<Orbit>>([
    {},
    { doing: "running", sessions: WORKING, changed: true, unread: { since: 1, reason: "folder" } },
    { doing: "stopping" },
    { reason: "folder" },
    { reason: "branches" },
    { away: "away" },
    { installed: false },
  ])("shows a member no button and no command: %o", (over) => {
    show(over, { admin: false });
    expect(buttons().filter((b) => b)).toEqual([]);
    expect(screen.queryByText(/orylunex service/)).toBeNull();
  });

  it("is started, and shows the state that was answered", async () => {
    const sent = show({}, { after: () => makeOrbit({ doing: "starting", step: "begin", wanted: true }) });
    press("Start");
    expect(await screen.findByText("Starting")).toBeTruthy();
    expect(sent()).toEqual([["start", {}]]);
  });

  it("takes no second click of a double click for the button that came in its place", async () => {
    const sent = show({}, { after: () => makeOrbit({ doing: "starting", wanted: true }) });
    press("Start");
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(sent().map(([name]) => name)).toEqual(["start"]);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Cancel" }).getAttribute("aria-disabled")).toBe("false"),
    );
    press("Cancel");
    await waitFor(() => expect(sent().map(([name]) => name)).toEqual(["start", "stop"]));
  });

  it("does not ask again by itself about an orbit that ended while it was asked", async () => {
    const running = makeOrbit({ doing: "running", sessions: WORKING });
    fakeApi({});
    const { client } = renderApp(<Shown admin />, { data: [[keys.orbit(1), running]] });
    const now = (orbit: Orbit) => act(() => void client.setQueryData(keys.orbit(1), orbit));
    press("Force stop…");
    expect(screen.getByRole("dialog")).toBeTruthy();
    now(makeOrbit());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    now(running);
    expect(await screen.findByText("Working")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says nothing of a window of Claude that is over", () => {
    const usage = { five_hour: { used: 100, until: inSeconds(-5) }, seven_day: { used: 30, until: inSeconds(99) } };
    show({ doing: "waiting", usage });
    expect(used()).toEqual([expect.stringMatching(/^Week30%, until /)]);
  });

  it.each([
    [503, "orbit_away", "The orbit service does not answer."],
    [422, "orbit_configuration", "The saved configuration of orbit is not right."],
  ])("says what is wrong with a start: %i %s", async (status, code, said) => {
    show({}, { after: () => ({ status, body: { detail: "x", code } }) });
    press("Start");
    expect((await screen.findByRole("alert")).textContent).toContain(said);
  });

  it("cannot be started before it is set up, and leads to what is missing", () => {
    show({ missing: "configuration" });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Start" }).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Configuration" })).toBeTruthy();
  });

  it("says who works on what, and how much of Claude is used", async () => {
    show({ doing: "running", sessions: WORKING, usage: { five_hour: { used: 41.6, until: null } } });
    const working = within(screen.getByRole("list", { name: "Working now" }));
    expect(await working.findByText("Pay by card")).toBeTruthy();
    expect(working.getByText("Leads the team")).toBeTruthy();
    expect(used()).toEqual(["5 hours42%"]);
  });

  it("asks before it stops by force, and does nothing when that is refused", async () => {
    const sent = show({ doing: "stopping", until: inSeconds(20), sessions: WORKING });
    expect(screen.getByText(/2 sessions still commit their work: \d+ seconds left/)).toBeTruthy();
    press("Force stop");
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText(/2 Claude Code sessions at work are ended at once/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    expect(sent()).toEqual([]);
    press("Force stop");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Force stop" }));
    await waitFor(() => expect(sent()).toEqual([["force-stop", undefined]]));
  });

  it.each([true, false])("tells everybody why it stopped, and an admin what to do (%s)", (admin) => {
    const about = { why: "the folder of the repository is not there: /work/shop" };
    show({ reason: "copy", about: admin ? about : {} }, { admin });
    expect(screen.getByText("The repository cannot be read")).toBeTruthy();
    expect(screen.queryByText(/\/work\/shop/) !== null).toBe(admin);
    expect(screen.queryByText(/then start again/) !== null).toBe(admin);
  });

  it("tells a full disk from a repository that cannot be read", () => {
    show({ reason: "copy", about: { reason: "disk", why: "the disk is full" } });
    expect(screen.getByText("The disk is full")).toBeTruthy();
    expect(screen.queryByText(/cannot be read/)).toBeNull();
  });

  it.each([
    ["disk", "The disk is full", "Make room, then start again."],
    ["restored", "Off since a backup was restored", "Start again when you are ready."],
  ])("says what to do after it ended because of: %s", (reason, title, todo) => {
    show({ reason });
    expect(screen.getByText(title)).toBeTruthy();
    expect(screen.getByText(todo)).toBeTruthy();
  });

  it("asks whose a repository is that orbit made, when nobody knows", async () => {
    const sent = show({ reason: "folder", about: { now: "/mine", made: true, found: true } });
    expect(screen.getByText(/is a repository that orbit made before/).textContent).toContain("/mine");
    press("Go on with this code");
    await waitFor(() => expect(sent()).toEqual([["start", { folder: "same" }]]));
    press("Begin anew");
    await waitFor(() => expect(sent()[1]).toEqual(["start", { folder: "new" }]));
  });

  it("tells a repository without a commit from one without the branch", () => {
    show({ reason: "base", about: { reason: "empty", why: "the repository has no commit yet" } });
    expect(screen.getByText("The repository has no commit yet")).toBeTruthy();
    expect(screen.queryByText(/base branch/)).toBeNull();
  });

  it("knows no reason it was not told of, and still says something", () => {
    show({ reason: "something new" });
    expect(screen.getByText("Orbit ended by itself several times")).toBeTruthy();
  });

  it("asks whether another folder is the same repository", async () => {
    const sent = show({ reason: "folder", about: { was: "/old/shop", now: "/new/shop" } });
    expect(screen.getByText("/old/shop")).toBeTruthy();
    press("Another one, begin anew");
    await waitFor(() => expect(sent()).toEqual([["start", { folder: "new" }]]));
  });

  it("asks what becomes of the code when no repository is named, or the one it made is gone", async () => {
    const about = { was: "/old/shop", now: "/mine", made: true };
    const sent = show({ reason: "folder", about });
    press("Go on with this code");
    await waitFor(() => expect(sent()).toEqual([["start", { folder: "same" }]]));
    show({ reason: "folder", about: { ...about, was: "/mine", gone: true } });
    expect(screen.getByText(/is not in/).textContent).toContain("/mine");
    expect(screen.getByRole("button", { name: "It is back, go on" })).toBeTruthy();
    show({ reason: "folder", about: { ...about, gone: true } });
    expect(screen.getByText(/orbit has no copy of it/).textContent).toContain("/old/shop");
  });

  it("goes on without branches, with their commits and what was decided before", async () => {
    const branches = { "orylunex/task-12": "abc" };
    const sent = show({ reason: "branches", about: { branches, copy: "/my copy", folder: "same" } });
    expect(screen.getByText(/git push '\/my copy' HEAD$/)).toBeTruthy();
    press("Go on without them");
    await waitFor(() => expect(sent()).toEqual([["start", { without: branches, folder: "same" }]]));
  });

  const CODE = makeOrbitCode();

  it("gives an admin the commands for a finished milestone, by its commit", async () => {
    show({ code: CODE });
    expect(await screen.findByText("Pay by card")).toBeTruthy();
    const commands = `cd ${CODE.repository} && git fetch ${CODE.copy_path} +refs/heads/orylunex/m-12:refs/remotes/orbit/m-12`;
    expect(screen.getByText((text) => text.startsWith(commands))).toBeTruthy();
    expect(screen.getByText("git switch main && git merge aaaaaaaaaaaa")).toBeTruthy();
    expect(screen.getByText(/ci\.yml/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Fetch now" })).toBeNull(); // nothing runs that could
  });

  it("says where the repository is that orbit made, and has no commands to merge", async () => {
    show({ code: { ...CODE, made: true } });
    expect(await screen.findByText("Pay by card")).toBeTruthy();
    expect(screen.getByText(/^git clone --branch main \/home\/me/)).toBeTruthy();
    expect(screen.getByText("Orbit merges what is approved into main while it runs.")).toBeTruthy();
    expect(screen.queryByText("How to merge it")).toBeNull();
    const [milestone] = CODE.milestones;
    show({
      code: {
        ...CODE,
        made: true,
        milestones: milestone ? [{ ...milestone, conflicts: ["a.ts"], held: "conflict" }] : [],
      },
    });
    expect(await screen.findByText(/both changed a\.ts/)).toBeTruthy();
    expect(screen.getByText("git push origin main")).toBeTruthy();
  });

  it.each([
    ["earlier", /holds work of #11, which nobody approved/, true],
    ["behind", /which is not merged either/, true],
    ["failed", /The log says why/, true],
    ["undone", /taken out again/, true],
    ["refused", /An admin refused/, true],
    ["asked", /an admin has to answer/, false],
  ] as const)("says why orbit does not merge an approved milestone: %s", async (held, words, byHand) => {
    const milestones = CODE.milestones.map((m) => ({ ...m, held, of: [11] }));
    show({ code: { ...CODE, made: true, milestones } });
    expect(await screen.findByText(words)).toBeTruthy();
    expect(screen.queryByText("How to merge it") !== null).toBe(byHand);
    expect(screen.queryByRole("link", { name: "Answer it" }) !== null).toBe(!byHand);
  });

  it("names a member the milestone, and sends them to an admin for its code", () => {
    show({ code: { ...CODE, copy_path: "" } }, { admin: false });
    expect(screen.getByText("Ask an admin for its code.")).toBeTruthy();
    expect(screen.queryByText(/git /)).toBeNull();
  });

  it("restarts for a changed configuration, and looks again at a repository it could not read", async () => {
    const unread = { since: 1_800_000_000, why: "/work/shop is gone", reason: "folder" };
    const sent = show({ doing: "running", changed: true, unread, code: CODE });
    expect(screen.getByText(/\/work\/shop is gone/)).toBeTruthy();
    press("Restart");
    await waitFor(() => expect(sent()).toHaveLength(1));
    await waitFor(() =>
      expect(screen.getByRole<HTMLButtonElement>("button", { name: "Fetch now" }).disabled).toBe(false),
    );
    press("Fetch now");
    await waitFor(() => expect(sent().map(([name]) => name)).toEqual(["restart", "fetch"]));
  });

  it("shows nothing old when the service does not answer", () => {
    show({ away: "away", wanted: true, reason: "login" });
    expect(screen.getByText("The orbit service does not answer")).toBeTruthy();
    expect(screen.getByText("orylunex service status")).toBeTruthy();
    expect(screen.queryByText("Stopped")).toBeNull();
  });

  it("says why a command was refused", async () => {
    show({}, { after: () => ({ status: 409, body: { detail: "x", code: "orbit_not_ready", missing: "pm" } }) });
    press("Start");
    expect((await screen.findByRole("alert")).textContent).toContain("The project has no PM agent.");
  });
});

it("says before a project is deleted that the code is nowhere else, when orbit made the repository", async () => {
  let made = true;
  fakeApi({ "GET /api/projects/3/orbit": () => makeOrbit({ code: makeOrbitCode({ made }) }) });
  const { client } = renderApp(<LeftBehind project={3} />);
  expect((await screen.findByText(/its code is only in/)).textContent).toContain("/home/me/.orylunex-workspaces/3.");
  expect(screen.getByText(/^git clone --branch main /)).toBeTruthy();
  expect(screen.getByText(/The code of #12 is not in main/).textContent).toContain("origin/orylunex/m-12");
  made = false;
  await act(() => client.invalidateQueries());
  expect((await screen.findByText(/copy of its code stays in/)).textContent).toContain("The code of #12 is only there");
});

it("says before a project is deleted that orbit may have its code, when it does not answer", async () => {
  fakeApi({ "GET /api/projects/3/orbit": () => makeOrbit({ away: "away" }) });
  renderApp(<LeftBehind project={3} />);
  expect((await screen.findByText(/Orbit does not answer/)).textContent).toContain("~/.orylunex-workspaces/3");
});

it("quotes a path for a terminal", () => {
  expect(quoted("/work/shop")).toBe("/work/shop");
  expect(quoted("/it's here")).toBe("'/it'\\''s here'");
});
