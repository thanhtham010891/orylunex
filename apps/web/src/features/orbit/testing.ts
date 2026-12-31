import type { Orbit, OrbitQuestionDetail } from "./types";

/** An orbit that can be started, for tests. */
export const makeOrbit = (over: Partial<Orbit> = {}): Orbit => ({
  installed: true,
  away: "",
  missing: "",
  doing: "off",
  wanted: false,
  changed: false,
  reason: "",
  about: {},
  at: null,
  by: null,
  step: "",
  waits: "",
  until: null,
  sessions: [],
  usage: {},
  paused: false,
  silent: false,
  unread: {},
  code: null,
  asks: 0,
  ...over,
});

/** New commits of the base branch, as orbit asks about them, for tests. */
export const makeOrbitQuestion = (over: Partial<OrbitQuestionDetail> = {}): OrbitQuestionDetail => ({
  id: 1,
  project: 3,
  kind: "base",
  title: "main has new commits (1a2b3c4d5e): use them",
  tasks: [],
  waits: false,
  asked_at: "2026-12-10T09:00:00+00:00",
  state: "open",
  closed_by: null,
  shown: "diff --git a/a.txt b/a.txt\nindex 1..2 100644\n--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-one\n+two",
  whole: true,
  is_diff: true,
  commits: ["1a2b3c4 Alice: Change a line"],
  files: ["a.txt"],
  command: "git -C /copy diff 1 2",
  more_commits: 0,
  more_files: 0,
  undone: true,
  ...over,
});
