/** The stream of `GET /api/changes`: the server rings when anybody wrote. Read with `fetch`, not `EventSource`, which
 * cannot send the sign-in key. */
import type { Query, QueryClient } from "@tanstack/react-query";
import { nowMs } from "../lib/orgDate";
import { request } from "./http";
import { keys } from "./keys";

/** The server says something every 15 seconds: after this long without a byte, the connection is dead. */
export const SILENCE_MS = 40_000;

/** The answers to one ring come within this. */
const JUST_MS = 2_000;

const FIRST_WAIT_MS = 1_000;
const LONGEST_WAIT_MS = 30_000;

/** A browser opens about six connections to a server (HTTP/1.1), for all its tabs: the windows shown side by side may
 * keep this many, and the others ask at an interval, or no request would get through. */
const MOST_STREAMS = 3;

const TRIED = keys.proposal(0)[1];

/** What a write can change with or without an event in the history: asked at every ring, if on screen. The rest is loaded
 * again only when the newest event changed. */
const rung = ({ queryKey: [name, part] }: Query) =>
  name === keys.latestEvent[0] ||
  name === keys.agentSessions[0] ||
  (name === "wiki" && part === "tree") ||
  name === keys.sessionSteps("")[0] ||
  name === keys.presence()[0] ||
  (name === keys.proposals[0] && part !== TRIED) ||
  // Not the lists of the agents' questions, which follow the counts.
  (name === keys.questionCounts[0] && (part === keys.questionCounts[1] || part === keys.orbitQuestions(0)[1]));

/** What an opened proposal would change: that it no longer can, or can again, may have no event. Asked apart, as the
 * server tries the change to say so: the rest does not wait for it. */
const tried = ({ queryKey: [name, part] }: Query) => name === keys.proposals[0] && part === TRIED;

/** What was asked at the ring that brought the news, or just after, is not to be asked again by the news. */
const justAsked = (client: QueryClient) => (query: Query) =>
  (rung(query) || tried(query)) &&
  (query.state.fetchStatus === "fetching" ||
    query.state.dataUpdatedAt > (client.getQueryState(keys.latestEvent)?.dataUpdatedAt ?? 0) - JUST_MS);

/** What seldom changes is loaded again at most this often: most news is about tasks, and agents make a lot of it. */
export const SELDOM_EVERY_MS = 30_000;

const SELDOM = new Set(
  [keys.settings, keys.tags, keys.trashCount, keys.scheduleTrashCount, keys.activeScheduleCount().slice(0, 1)].map(
    String,
  ),
);

/** The settings, the tags in use, and the counts of the sidebar that no ring asks for. */
const seldom = ({ queryKey }: Query) => SELDOM.has(String(queryKey)) || SELDOM.has(String(queryKey[0]));

/** Whether the news may leave a query as it is, for now: it seldom changes and was read a moment ago. What was left is
 * loaded once SELDOM_EVERY_MS have passed, unless something loaded it meanwhile, so nothing stays out of date;
 * also in a tab hidden meanwhile, for when it is shown again. */
function putOff(client: QueryClient): (query: Query) => boolean {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let leftAt = 0;
  return (query) => {
    const age = nowMs() - query.state.dataUpdatedAt; // below 0 once the computer's clock was set back
    // An answer on its way may be older than the news: asked again.
    if (!seldom(query) || query.state.fetchStatus !== "idle" || age < 0 || age >= SELDOM_EVERY_MS) return false;
    leftAt = nowMs();
    timer ??= setTimeout(() => {
      timer = undefined;
      void client.invalidateQueries({ predicate: (q) => seldom(q) && q.state.dataUpdatedAt <= leftAt });
    }, SELDOM_EVERY_MS);
    return true;
  };
}

/** Asks for `which`, what a ring may be about. One round at a time: a ring during it starts another after it, and none cancels an
 * answer on its way. */
function asker(client: QueryClient, signal: AbortSignal, which: (query: Query) => boolean): () => Promise<void> {
  let asking = false;
  let again = false;
  return async () => {
    again = true;
    if (asking) return;
    asking = true;
    while (again && !signal.aborted) {
      again = false;
      await client.invalidateQueries({ predicate: which });
    }
    asking = false;
  };
}

/** Follows the changes until `signal`, opening the stream again whenever it breaks. While it is open, `onListening` has
 * what the news need not load again; else undefined. */
export async function followChanges(
  client: QueryClient,
  onListening: (loaded: ((query: Query) => boolean) | undefined) => void,
  signal: AbortSignal,
): Promise<void> {
  const ask = asker(client, signal, rung);
  const askTried = asker(client, signal, tried);
  const asked = justAsked(client);
  const later = putOff(client);
  const loaded = (query: Query) => asked(query) || later(query);
  let wait = FIRST_WAIT_MS;
  while (!signal.aborted) {
    await inOneOfTheStreams(signal, async (held) => {
      try {
        await listen(
          held,
          () => {
            void ask();
            void askTried();
          },
          () => {
            wait = FIRST_WAIT_MS;
            onListening(loaded);
          },
        );
      } catch {
        // Refused, cut or silent: opened again below. A session that ended was told by `request`.
      }
      if (!signal.aborted) onListening(undefined);
    });
    await pause(wait, signal);
    wait = Math.min(wait * 2, LONGEST_WAIT_MS);
  }
}

/** One stream, until it ends. */
async function listen(signal: AbortSignal, onRing: () => void, onOpen: () => void): Promise<void> {
  const silent = new AbortController();
  let timer = setTimeout(() => silent.abort(), SILENCE_MS);
  try {
    const res = await request("/api/changes", { signal: AbortSignal.any([signal, silent.signal]) });
    const reader = res.body?.pipeThrough(new TextDecoderStream()).getReader();
    if (!reader) return;
    let text = "";
    for (let open = false; ; open = true) {
      const { done, value } = await reader.read();
      if (done || signal.aborted) return;
      if (!open) onOpen();
      clearTimeout(timer);
      timer = setTimeout(() => silent.abort(), SILENCE_MS);
      const events = (text + value).split("\n\n");
      text = events.pop() ?? "";
      if (events.some((event) => event.startsWith("event: changed"))) onRing();
    }
  } finally {
    clearTimeout(timer);
  }
}

/** Runs `follow` while this tab holds one of the browser's few streams; not at all when others hold them. It is given
 * a signal that also aborts when the place is lost. */
async function inOneOfTheStreams(signal: AbortSignal, follow: (held: AbortSignal) => Promise<void>): Promise<void> {
  const locks = (navigator as { locks?: LockManager }).locks;
  if (!locks) return inOneOfTheMarks(signal, follow);
  let held = false;
  for (let place = 0; place < MOST_STREAMS && !held; place++) {
    await locks.request(`orylunex.changes.${place}`, { ifAvailable: true }, async (lock) => {
      if (!lock) return;
      held = true;
      await follow(signal);
    });
  }
}

const MARK_EVERY_MS = 5_000;
const MARK_LASTS_MS = 15_000;
/** Two tabs may take a place at the same moment: the last to write has it, and the other sees that after this. */
const MARK_SETTLES_MS = 100;

/** The same where browsers give no locks, which is over plain http on a network: each stream keeps a mark in the
 * browser's storage while it is open, and one that is no longer renewed is free. A tab in the background renews late,
 * and ends its stream when it finds another in its place. Without storage, no stream. */
async function inOneOfTheMarks(signal: AbortSignal, follow: (held: AbortSignal) => Promise<void>): Promise<void> {
  const me = `${Math.random()}`;
  const read = (key: string) => (localStorage.getItem(key) ?? "").split(" ");
  const isFree = (key: string) => {
    const [at, owner] = read(key);
    return !owner || Math.abs(nowMs() - Number(at)) >= MARK_LASTS_MS;
  };
  try {
    const key = Array.from({ length: MOST_STREAMS }, (_, place) => `orylunex.changes.${place}`).find(isFree);
    if (!key) return;
    const lost = new AbortController();
    const mark = () => {
      if (read(key)[1] === me || isFree(key)) localStorage.setItem(key, `${nowMs()} ${me}`);
      else lost.abort();
    };
    const free = () => {
      if (read(key)[1] === me) localStorage.removeItem(key);
    };
    mark();
    const timer = setInterval(mark, MARK_EVERY_MS);
    // A page that is loaded again ends without the rest of this.
    window.addEventListener("pagehide", free);
    try {
      await pause(MARK_SETTLES_MS, signal);
      mark();
      if (!lost.signal.aborted) await follow(AbortSignal.any([signal, lost.signal]));
    } finally {
      clearInterval(timer);
      window.removeEventListener("pagehide", free);
      free();
    }
  } catch {
    // Storage is blocked: the interval remains.
  }
}

/** Waits `ms`, or less when `signal` aborts. */
const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((done) => {
    if (signal.aborted) return done();
    const timer = setTimeout(end, ms);
    function end() {
      clearTimeout(timer);
      signal.removeEventListener("abort", end);
      done();
    }
    signal.addEventListener("abort", end);
  });
