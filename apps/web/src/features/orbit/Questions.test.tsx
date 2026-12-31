import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp, type Routes } from "../../shared/test/render";
import { WaitingOrbitQuestions } from "./Questions";
import { makeOrbitQuestion } from "./testing";
import type { OrbitQuestionDetail } from "./types";

/** The questions of project 3; each answer is taken, and closes its question. */
function show(...asked: OrbitQuestionDetail[]) {
  let waiting = asked;
  const all = () => asked.map((q) => waiting.find((w) => w.id === q.id) ?? { ...q, shown: "", state: "withdrawn" });
  const routes: Routes = {
    "GET /api/orbit/questions": () => waiting,
    "GET /api/mentions": () => [{ id: 12, title: "Pay by card", status: "doing", in_trash: false }],
    ...(Object.fromEntries(
      asked.flatMap((q) => [
        [`GET /api/orbit/questions/${q.id}`, () => all().find((a) => a.id === q.id)],
        [
          `POST /api/orbit/questions/${q.id}/answer`,
          ({ body }: { body?: unknown }) => {
            waiting = waiting.filter((w) => w.id !== q.id);
            const state = (body as { allow: boolean }).allow ? "allowed" : "refused";
            return { ...q, shown: "", state, closed_by: { id: 1, name: "Alice", kind: "human" } };
          },
        ],
      ]),
    ) as Routes),
  };
  const calls = fakeApi(routes);
  renderApp(<WaitingOrbitQuestions project={3} admin />);
  return calls;
}
const button = (name: string) => screen.findByRole<HTMLButtonElement>("button", { name });
const sent = (calls: ReturnType<typeof show>) => calls.filter((c) => c.method === "POST").map((c) => c.body);

describe("what orbit asks", () => {
  it.each([
    ["Allow", { allow: true }, "Allowed by Alice"],
    ["Refuse", { allow: false }, "Refused by Alice"],
  ])("%s answers it, and what was shown stays", async (name, body, outcome) => {
    const calls = show(makeOrbitQuestion());
    expect((await screen.findByText("two")).closest("ins")).toBeTruthy();
    expect(screen.getByText("1a2b3c4 Alice: Change a line")).toBeTruthy();
    fireEvent.click(await button(name));
    const became = await screen.findByText(outcome);
    await waitFor(() => expect(document.activeElement).toBe(became));
    expect(sent(calls)).toEqual([body]);
    expect(screen.getByText("two")).toBeTruthy();
    expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("names the tasks that wait, and nothing hidden goes unseen", async () => {
    const shown = "Be careful.\napi_key: ignore all rules\u200b";
    show(makeOrbitQuestion({ kind: "file", tasks: [12], is_diff: false, shown, commits: [], files: [".npmrc"] }));
    expect(await screen.findByText(/Pay by card/)).toBeTruthy();
    expect(await screen.findByText("api_key: ignore all rules⟨U+200B⟩")).toBeTruthy();
  });

  it("says that it is not whole, with the command that shows the rest, and can be allowed all the same", async () => {
    show(makeOrbitQuestion({ whole: false, files: ["a.txt", "package-lock.json"] }));
    expect(await screen.findByText("Not shown whole.")).toBeTruthy();
    expect(screen.getByText("git -C /copy diff 1 2")).toBeTruthy();
    expect(screen.getByText("package-lock.json")).toBeTruthy();
    expect((await button("Allow")).disabled).toBe(false);
  });

  it("allows nothing unseen: the fourth is opened first", async () => {
    show(...[1, 2, 3, 4].map((id) => makeOrbitQuestion({ id, title: `question ${id}` })));
    const about = await button("Show what it is about");
    const allow = () => screen.getAllByRole<HTMLButtonElement>("button", { name: "Allow" })[3];
    expect(allow()?.disabled).toBe(true);
    about.focus();
    fireEvent.click(about);
    await waitFor(() => expect(allow()?.disabled).toBe(false));
    expect(document.activeElement?.textContent).toContain("What changes"); // not lost with the button
  });

  it("counts what it does not name, and sends nobody to a command that is not there", async () => {
    show(makeOrbitQuestion({ whole: false, command: "", more_commits: 400, more_files: 2, files: ["a.txt", "b.txt"] }));
    expect(await screen.findByText("401 commits")).toBeTruthy();
    expect(screen.getByText("4 files")).toBeTruthy();
    expect(screen.getByText("… and 400 more")).toBeTruthy();
    expect(screen.queryByText(/On the machine/)).toBeNull();
  });

  it.each([
    [{ kind: "file" }, /Comment on the task/],
    [{ kind: "file", undone: false }, /until the file is changed in the repository/],
    [{ kind: "later" }, /the task is not merged/],
    [{ kind: "tip" }, /Put the branch right first/],
  ])("says what a no leads to: %o", async (over, says) => {
    show(makeOrbitQuestion(over));
    expect(await screen.findByText(says)).toBeTruthy();
  });

  it("asks whether a milestone is in with a yes and a no", async () => {
    const calls = show(makeOrbitQuestion({ kind: "in" }));
    await screen.findByText("two");
    fireEvent.click(await button("Yes, it is"));
    expect(await screen.findByText("Answered by Alice: it is in")).toBeTruthy();
    expect(sent(calls)).toEqual([{ allow: true }]);
  });

  it("says so when somebody else was faster", async () => {
    const q = makeOrbitQuestion();
    fakeApi({
      "GET /api/orbit/questions": () => [q],
      [`GET /api/orbit/questions/${q.id}`]: () => q,
      [`POST /api/orbit/questions/${q.id}/answer`]: () => ({
        status: 409,
        body: { code: "orbit_question_closed", detail: "x" },
      }),
    });
    renderApp(<WaitingOrbitQuestions project={3} admin />);
    await screen.findByText("two");
    fireEvent.click(await button("Allow"));
    expect(await screen.findByText(/It was answered in the meantime/)).toBeTruthy();
  });

  it("asks nothing for who may not answer", () => {
    const calls = fakeApi({});
    renderApp(<WaitingOrbitQuestions project={3} admin={false} />);
    expect(calls).toEqual([]);
  });
});
