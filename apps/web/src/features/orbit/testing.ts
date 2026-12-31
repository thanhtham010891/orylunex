import type { Orbit } from "./types";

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
  ...over,
});
