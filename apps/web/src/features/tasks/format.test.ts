import { describe, expect, it } from "vitest";
import {
  STATUS_LABEL,
  USER_STATUSES,
  isOpen,
  plainPreview,
  statusLabel,
  statusText,
  taskListProgress,
  untilLabel,
} from "./format";
import { makeTask } from "./testing";

describe("statuses", () => {
  it("counts open, in progress and pending as unfinished", () => {
    expect(
      ["open", "in_progress", "pending", "done", "missed", "skipped"].filter((s) => isOpen({ status: s as never })),
    ).toEqual(["open", "in_progress", "pending"]);
  });

  it("never offers pending to milestones and runs", () => {
    expect(USER_STATUSES.normal).toContain("pending");
    expect(USER_STATUSES.milestone).toEqual(["open", "done"]);
    expect(USER_STATUSES.schedule).not.toContain("pending");
  });

  it("shows the project status name, else the category label", () => {
    expect(statusLabel(makeTask({ status: "pending" }))).toBe(STATUS_LABEL.pending);
    const info = { id: 5, name: "Review", color: "violet", category: "in_progress" } as const;
    expect(statusLabel(makeTask({ status: "in_progress", status_info: info }))).toBe("Review");
  });
});

describe("pending until a date", () => {
  it("adds the resume date to a pending task's status", () => {
    const info = { id: 3, name: "On hold", color: "amber", category: "pending" } as const;
    expect(statusText(makeTask({ status: "pending", status_info: info, resume_on: "2026-12-20" }))).toBe(
      `On hold · ${untilLabel("2026-12-20")}`,
    );
    expect(untilLabel("2026-12-20")).toMatch(/^until .*20/);
    expect(statusText(makeTask({ status: "pending", status_info: info }))).toBe("On hold");
  });
});

describe("plainPreview", () => {
  it("keeps the words of a markdown description on one line", () => {
    expect(
      plainPreview("# Goal\n**Ship** the *beta* with `npm run build`\n\n- [x] tests\n- see [spec](https://x.y)"),
    ).toBe("Goal Ship the beta with npm run build tests see spec");
  });

  it("leaves out table borders, HTML tags and code fences", () => {
    expect(
      plainPreview('<p align="center">Hi</p>\n\n| Step | Asks for |\n|---|:--|\n| 1 | address |\n```js\nx()\n```'),
    ).toBe("Hi Step Asks for 1 address x()");
  });

  it("leaves plain text and words with underscores alone", () => {
    expect(plainPreview("Call the bank about snake_case_name, 2 * 3 = 6 - 1 or a|b")).toBe(
      "Call the bank about snake_case_name, 2 * 3 = 6 - 1 or a|b",
    );
  });

  it("stays fast on the longest description, whatever it holds", () => {
    const longest = 50_000;
    const hostile = ["\n \n", "-", "<", " ", "|-", "**a", "a\n"].map((part) =>
      `a${part.repeat(Math.ceil(longest / part.length))}`.slice(0, longest),
    );
    for (const text of hostile) {
      const started = performance.now();
      plainPreview(text);
      expect(performance.now() - started).toBeLessThan(50);
    }
  });

  it("previews only the start of a long description", () => {
    expect(plainPreview(`Start ${"word ".repeat(20_000)}`).length).toBeLessThanOrEqual(500);
  });
});

describe("task lists", () => {
  it("counts the ticked and all items, nested, numbered and quoted ones too", () => {
    const text =
      "- [x] one\n- [ ] two\n  - [X] nested\n1. [ ] numbered\n> - [x] quoted\n- [ ]\n- plain\n[ ] not a list";
    expect(taskListProgress(text)).toEqual({ done: 3, total: 5 });
  });

  it("leaves out lists inside code blocks", () => {
    expect(taskListProgress("```md\n- [ ] in code\n````\n- [x] after\n~~~\n- [ ] tilde\n~~~")).toEqual({
      done: 1,
      total: 1,
    });
    expect(taskListProgress("")).toEqual({ done: 0, total: 0 });
  });
});
