// Measures the heavy screens in Chromium with the production build:
//   pnpm run perf            builds the UI, seeds a new database of 5,000 tasks in the temp folder, prints two tables
//   pnpm run perf network    only the second table: requests and waiting, on this machine and as from a remote server
//   pnpm run perf screens    only the first: what the browser itself takes to draw the heavy screens
// It measures, it checks nothing: compare two versions on the same machine. Not part of `pnpm run check`.
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, rmSync } from "node:fs";
import { connect, createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const TASKS = 5000;
const RUNS = 5;
/** A port no server listens on now: the e2e servers have 8124 and 8125, and both may run at once. */
const freePort = () =>
  new Promise((resolve, reject) => {
    const probe = createServer().once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => resolve(port));
    });
  });
const only = process.argv[2];
if (only && !["network", "screens"].includes(only)) throw new Error(`unknown part: ${only}`);
const PORT = await freePort();
const BASE = `http://127.0.0.1:${PORT}`;
const root = fileURLToPath(new URL("../..", import.meta.url));

// Never data/orylunex.db: the benchmark's seed, in a new folder, deleted at the end.
const folder = mkdtempSync(join(tmpdir(), "orylunex-perf-"));
const seed = `import sys; from pathlib import Path; sys.path.insert(0, "scripts/server"); import bench; bench.seed(Path(sys.argv[1]), ${TASKS})`;
execFileSync("uv", ["run", "python", "-W", "ignore", "-c", seed, folder], { cwd: root, stdio: "inherit" });
// The admin the seed sets up (scripts/server/bench.py).
const ADMIN = { name: "bench", password: "only for this temp database" };

// Its own process group, so stopping it also stops the Python process that uv starts.
const server = spawn("uv", ["run", "orylunex", "--db", join(folder, "b.db"), "serve", "--port", String(PORT)], {
  cwd: root,
  stdio: "ignore",
  detached: true,
  env: { ...process.env, ORYLUNEX_SCHEDULER_INTERVAL: "0", ORYLUNEX_BACKUPS_KEPT: "0" },
});

const ROW = "ul[aria-label=Tasks] > li";
const SCREENS = [
  ["List", "/tasks", ROW, 50],
  ["Board", "/tasks?view=board", "li[draggable]", 50],
  ["Timeline of a project (500)", "/projects/1/tasks?view=timeline", "[data-bar-id]", 10],
  ["Timeline of all tasks (5,000)", "/tasks?view=timeline", "[data-bar-id]", 10],
];
const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
const enough = ([selector, count]) => document.querySelectorAll(selector).length >= count;

/** Signs in as the web UI does: the cookie and the key every page of `context` starts with. */
async function signIn(context, base = BASE) {
  const answer = await context.request.post(`${base}/api/session`, { data: ADMIN });
  if (!answer.ok()) throw new Error(`cannot sign in: ${answer.status()}`);
  const { key } = await answer.json();
  await context.addInitScript((value) => localStorage.setItem("orylunex.key", value), key);
}

async function openPage(context, slowdown) {
  const page = await context.newPage();
  const session = await context.newCDPSession(page);
  await session.send("Emulation.setCPUThrottlingRate", { rate: slowdown });
  return page;
}

/** Milliseconds until `count` elements are shown, and the number of elements on the page. */
async function load(context, slowdown, path, selector, count) {
  const times = [];
  let elements = 0;
  // The first load fills the HTTP cache and is not counted.
  for (let run = 0; run <= RUNS; run++) {
    const page = await openPage(context, slowdown);
    await page.goto(BASE + path);
    await page.waitForFunction(enough, [selector, count], { polling: "raf", timeout: 120_000 });
    if (run) times.push(await page.evaluate(() => performance.now()));
    elements = await page.evaluate(() => document.querySelectorAll("*").length);
    await page.close();
  }
  return { ms: median(times), elements };
}

/** Ticks the first task: milliseconds until the toast, and how many rows React wrote to. */
async function tick(page) {
  return page.evaluate(async (selector) => {
    const list = document.querySelector(selector).parentElement;
    const rows = new Set();
    const observer = new MutationObserver((records) => {
      for (const { target } of records) {
        const row = (target instanceof Element ? target : target.parentElement)?.closest("li");
        if (row) rows.add(row);
      }
    });
    observer.observe(list, { subtree: true, childList: true, attributes: true, characterData: true });
    const toasts = () => document.body.innerText.split("Marked as done").length;
    const before = toasts();
    const start = performance.now();
    list.querySelector('button[title="Mark as done"]').click();
    while (toasts() === before) await new Promise(requestAnimationFrame);
    const ms = performance.now() - start;
    await new Promise((resolve) => setTimeout(resolve, 1000));
    observer.disconnect();
    return { ms, rows: rows.size, of: list.children.length };
  }, ROW);
}

/** One round trip to the remote server. */
const REMOTE_MS = 80;

/**
 * The address of the server as seen from far away: bytes take half of `roundTrip` each way, and a new connection first
 * takes one round trip. The browser's own emulation delays requests but not connections, so it would not show what
 * opening one costs.
 */
async function farAway(roundTrip) {
  const proxy = createServer({ noDelay: true }, (near) => {
    const far = connect({ port: PORT, host: "127.0.0.1", noDelay: true });
    const open = performance.now() + roundTrip;
    const pass = (from, to, after = 0) => {
      const later = (act) => setTimeout(act, Math.max(roundTrip / 2, after - performance.now() + roundTrip / 2));
      from.on("data", (bytes) => later(() => to.writable && to.write(bytes)));
      from.on("end", () => later(() => to.end()));
      from.on("error", () => to.destroy());
    };
    pass(near, far, open);
    pass(far, near);
  });
  await once(proxy.listen(0, "127.0.0.1"), "listening");
  return { proxy, base: `http://127.0.0.1:${proxy.address().port}` };
}

/** What a page asks the API for since `reset`: each request's path, start and end, in ms. */
async function recordRequests(page) {
  const session = await page.context().newCDPSession(page);
  await session.send("Network.enable");
  let calls = new Map();
  let start = 0;
  session.on("Network.requestWillBeSent", ({ requestId, request }) => {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith("/api/")) calls.set(requestId, { pathname, end: null });
  });
  for (const event of ["Network.loadingFinished", "Network.loadingFailed"])
    session.on(event, ({ requestId }) => {
      const call = calls.get(requestId);
      if (call) call.end = performance.now() - start;
    });
  return {
    reset() {
      calls = new Map();
      start = performance.now();
    },
    since: () => performance.now() - start,
    async all() {
      // Done once nothing was asked for, or is on its way, for a while.
      for (let quiet = 0, seen = 0; quiet < 5; quiet++) {
        await new Promise((resolve) => setTimeout(resolve, 60));
        const list = [...calls.values()];
        if (list.length !== seen || list.some((c) => c.end === null)) quiet = -1;
        seen = list.length;
      }
      return [...calls.values()];
    },
  };
}

const TASK_PANELS = "[role=tablist][aria-label='Task details']";
/** Each action: `before` gets the page ready, `act` starts what is timed, `shown` is there when it is done
 * (or `act` returns how to wait for it). */
const ACTIONS = [
  { name: "Reload a project's list", path: "/projects/1/tasks", shown: ROW },
  {
    name: "Open a task from the list",
    before: (page) => page.locator(ROW).first().waitFor(),
    act: (page, run) => page.locator(ROW).nth(run).locator("a[data-row-link]").click(),
    shown: TASK_PANELS,
  },
  {
    name: "Open a task after reading for 10 s",
    before: (page) => page.locator(ROW).first().waitFor(),
    rest: 10_000,
    act: (page, run) => page.locator(ROW).nth(run).locator("a[data-row-link]").click(),
    shown: TASK_PANELS,
  },
  {
    name: "Tick a task, 200 rows loaded",
    async before(page) {
      await page.locator(ROW).first().waitFor();
      while ((await page.locator(ROW).count()) < 200) {
        const shown = await page.locator(ROW).count();
        await page.getByRole("button", { name: "Show more" }).click();
        await page.waitForFunction(enough, [ROW, shown + 1]);
      }
    },
    // Another task each time: the pages were all opened before the first tick. Shown once its row changed, or left.
    async act(page, run) {
      const free = page.locator(ROW).filter({ hasNotText: /blocked/i });
      const button = free.locator('button[title="Mark as done"]').nth(run);
      const id = await button.evaluate((el) => el.closest("li").dataset.id);
      await button.click();
      return () =>
        page.waitForFunction(
          (row) => !document.querySelector(`${row} button[title="Mark as done"]`),
          `${ROW}[data-id="${id}"]`,
          { polling: "raf" },
        );
    },
  },
  {
    // The page asks every 10 s, so the time says little: the number of requests is what each event costs.
    name: "Follow a change made elsewhere",
    before: (page) => page.locator(ROW).first().waitFor(),
    async act(page, run) {
      const id = await page.locator(ROW).nth(run).getAttribute("data-id");
      const headers = {
        "X-Requested-With": "orylunex",
        "X-Orylunex-Key": await page.evaluate(() => localStorage.getItem("orylunex.key")),
      };
      // Not sent by the page, so not counted.
      const { version } = await (await page.request.get(`${BASE}/api/tasks/${id}`, { headers })).json();
      const title = `Renamed ${run} at ${performance.now()}`;
      const answer = await page.request.patch(`${BASE}/api/tasks/${id}`, { headers, data: { version, title } });
      if (!answer.ok()) throw new Error(`cannot rename a task: ${answer.status()}`);
      return () => page.getByRole("link", { name: title }).first().waitFor();
    },
  },
];

/** Until `selector` is on the page, seen at the next frame: a locator's own `waitFor` looks only every half second. */
const until = (page, selector) => page.waitForFunction(enough, [selector, 1], { polling: "raf" });

/**
 * Runs `action` RUNS times, each in a page of its own; resolves to the medians. The pages are opened together, rest,
 * then act one after the other.
 */
async function timeAction(browser, base, { path = "/projects/1/tasks", before, rest = 500, act, shown }) {
  // A context each, so connections of its own; the code is in the HTTP cache, as on a second visit.
  const contexts = [];
  for (let run = 0; run < RUNS; run++) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    // One at a time: the server checks few passwords at once.
    await signIn(context, base);
    contexts.push(context);
  }
  const open = async (context, run) => {
    const page = await context.newPage();
    await page.goto(base + path);
    await (before ? before(page) : until(page, shown));
    const calls = await recordRequests(page);
    await calls.all();
    return { run, context, page, calls };
  };
  const measure = async ({ run, context, page, calls }) => {
    calls.reset();
    const changed = await (act ? act(page, run) : page.reload({ waitUntil: "commit" }));
    await (shown ? until(page, shown) : changed());
    const content = calls.since();
    const all = await calls.all();
    const lists = all.filter((c) => c.pathname === "/api/tasks").map((c) => c.end);
    await context.close();
    return { content, requests: all.length, list: Math.max(0, ...lists), last: Math.max(0, ...all.map((c) => c.end)) };
  };
  const pages = await Promise.all(contexts.map(open));
  await new Promise((resolve) => setTimeout(resolve, rest));
  const results = [];
  for (const page of pages) results.push(await measure(page));
  const of = (key) => Math.round(median(results.map((r) => r[key])));
  return { content: of("content"), requests: of("requests"), list: of("list"), last: of("last") };
}

async function measureNetwork(browser) {
  console.log("| Action | Round trip | Shown, ms | Lists back, ms | All back, ms | API requests |");
  console.log("|---|---|---|---|---|---|");
  for (const roundTrip of [0, REMOTE_MS]) {
    const { proxy, base } = await farAway(roundTrip);
    for (const action of ACTIONS) {
      const { content, list, last, requests } = await timeAction(browser, base, action);
      console.log(`| ${action.name} | ${roundTrip} ms | ${content} | ${list || "–"} | ${last} | ${requests} |`);
    }
    proxy.close();
  }
}

async function measureScreens(browser) {
  console.log("| Screen or action | CPU | ms | Notes |\n|---|---|---|---|");
  for (const slowdown of [1, 4]) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    await signIn(context);
    for (const [name, path, selector, count] of SCREENS) {
      const { ms, elements } = await load(context, slowdown, path, selector, count);
      console.log(`| ${name} | ${slowdown}x | ${Math.round(ms)} | ${elements} elements |`);
    }
    const page = await openPage(context, slowdown);
    await page.goto(BASE + "/tasks");
    await page.locator(ROW).first().waitFor();
    for (const target of [50, 200]) {
      while ((await page.locator(ROW).count()) < target) {
        const shown = await page.locator(ROW).count();
        await page.getByRole("button", { name: "Show more" }).click();
        await page.waitForFunction(enough, [ROW, shown + 1]);
      }
      const ticks = [];
      for (let run = 0; run < RUNS; run++) ticks.push(await tick(page));
      const { of } = ticks[0];
      const note = `${Math.max(...ticks.map((t) => t.rows))} of ${of} rows written to`;
      console.log(
        `| Tick a task, ${of} rows loaded | ${slowdown}x | ${Math.round(median(ticks.map((t) => t.ms)))} | ${note} |`,
      );
    }
    await context.close();
  }
}

try {
  for (let i = 0; ; i++) {
    try {
      await fetch(BASE);
      break;
    } catch (error) {
      if (i > 100) throw error;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  }
  const browser = await chromium.launch();
  console.log(`Chromium ${browser.version()}, ${TASKS} tasks, medians of ${RUNS}\n`);
  if (only !== "network") await measureScreens(browser);
  if (!only) console.log("");
  if (only !== "screens") await measureNetwork(browser);
  await browser.close();
} finally {
  process.kill(-server.pid);
  if (server.exitCode === null && server.signalCode === null) await once(server, "exit");
  rmSync(folder, { recursive: true, force: true });
}
