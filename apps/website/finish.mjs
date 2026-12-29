// "What delays the project" on the home page: a project of `orylunex sample`, on the day of the screenshots. The build
// draws it, so it is there without JavaScript; the browser imports this same file to answer the two buttons.
// The numbers follow the app: apps/server/src/orylunex/timeline/cpm.py and shift.py, every day being a working day.
const TODAY = Date.UTC(2026, 11, 24);
const DAY = 86_400_000;
// First and last day, counted from TODAY.
const DESIGN = [-8, -1];
const BUILD = [1, 11];
const TEST = [12, 16];
const LIVE = 18;
const FEEDBACK = [19, 26];
/** By how much each other task can slip. */
const SLACK = {
  "Build the home page": 10,
  "Translate into French": 14,
  "Write the product pages": 14,
  "Choose new photos": 27,
};
export const LESS = -5;
export const MORE = 10;

export const date = (day) =>
  new Date(TODAY + day * DAY).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const span = ([first, last]) => `${date(first)} – ${date(last)}`;
const days = (n) => `${n} ${n === 1 ? "day" : "days"}`;
const length = ([first, last]) => last - first + 1;

/** `more`: days given to "Build the checkout"; `moved`: by how many days the tasks that follow it were moved. */
export function plan(more = 0, moved = 0) {
  const behind = more - moved;
  const by = `${Math.abs(behind)} working ${Math.abs(behind) === 1 ? "day" : "days"}`;
  return {
    live: date(LIVE + moved),
    before: moved ? date(LIVE) : "",
    // The durations count, not the dates: the path is longer before anyone moves a task.
    path: days(length(DESIGN) + length(BUILD) + more + length(TEST) + length(FEEDBACK)),
    // The test begins before the checkout is built.
    conflicts: behind > 0 ? 1 : 0,
    design: span(DESIGN),
    build: span([BUILD[0], BUILD[1] + more]),
    buildDays: days(length(BUILD) + more),
    test: span([TEST[0] + moved, TEST[1] + moved]),
    testDays: days(length(TEST)),
    question: behind
      ? `"Build the checkout" is now due ${by} ${behind > 0 ? "later" : "earlier"}. 3 tasks wait for it: move them by ${by} too?`
      : "",
    slack: Object.entries(SLACK).map(([name, n]) => ({ name, days: n + more, says: days(n + more) })),
  };
}

const icon = (path) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
export const MILESTONE = icon("M12 2.5l9.5 9.5-9.5 9.5L2.5 12z");
const width = (n) => `${Math.min(100, n * 2.5)}%`;

export function draw() {
  const p = plan();
  const task = (name, says, when) => `<li><b>${name}</b><small>${says}</small><span class="when">${when}</span></li>`;
  const steps = `<span class="steps"><button type="button" data-step="-1" aria-label="One day less for Build the checkout">${icon("M5 12h14")}</button><button type="button" data-step="1" aria-label="One day more for Build the checkout">${icon("M12 5v14M5 12h14")}</button></span>`;
  return `<div class="finish"><div><p class="what">${MILESTONE} Website goes live</p>
<p class="live"><output data-live>${p.live}</output><s data-before hidden></s></p></div>
<dl><div><dt>Critical path</dt><dd data-path>${p.path}</dd></div><div><dt>Date conflicts</dt><dd data-conflicts>${p.conflicts}</dd></div></dl></div>
<p class="label">These three tasks decide the date</p>
<ul class="chain">${task("Test on phones and tablets", p.testDays, `<span data-test>${p.test}</span>`)}
${task("Build the checkout", `<span data-build-days>${p.buildDays}</span>. Add a day and see what changes.`, `<span data-build>${p.build}</span>${steps}`)}
${task("Design the checkout", '<span class="late">Overdue, in review, 3 of 4 steps</span>', p.design)}</ul>
<div class="ask" hidden><p data-question role="status"></p><div><button type="button" data-keep>Keep their dates</button><button type="button" class="main" data-move>Move 3 tasks</button></div></div>
<p class="label">These tasks can be late without moving the date</p>
<ul class="slack">${p.slack.map((s) => `<li><span>${s.name}</span><i style="width:${width(s.days)}"></i><em>${s.says}</em></li>`).join("")}</ul>`;
}

/** In the browser. */
export function start(box) {
  const at = (name) => box.querySelector(`[data-${name}]`);
  const [less, more] = box.querySelectorAll("[data-step]");
  const ask = box.querySelector(".ask");
  let given = 0;
  let moved = 0;
  const show = () => {
    const p = plan(given, moved);
    for (const [name, text] of [
      ["live", p.live],
      ["before", p.before],
      ["path", p.path],
      ["conflicts", p.conflicts],
      ["test", p.test],
      ["build", p.build],
      ["build-days", p.buildDays],
      ["question", p.question],
    ]) {
      at(name).textContent = text;
    }
    at("before").hidden = !p.before;
    at("conflicts").classList.toggle("late", p.conflicts > 0);
    ask.hidden = !p.question;
    box.querySelectorAll(".slack li").forEach((li, i) => {
      li.querySelector("i").style.width = width(p.slack[i].days);
      li.querySelector("em").textContent = p.slack[i].says;
    });
    // Not `disabled`: the button would lose the focus of the keyboard at its last step.
    less.setAttribute("aria-disabled", given <= LESS);
    more.setAttribute("aria-disabled", given >= MORE);
  };
  for (const button of [less, more]) {
    button.addEventListener("click", () => {
      if (button.getAttribute("aria-disabled") === "true") return;
      given += Number(button.dataset.step);
      show();
    });
  }
  at("move").addEventListener("click", () => {
    moved = given;
    show();
    more.focus();
  });
  at("keep").addEventListener("click", () => {
    ask.hidden = true;
    more.focus();
  });
}
