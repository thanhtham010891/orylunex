// The home page. What Orylunex claims, does and does not do is said by the README and the changelog of the latest
// version; here are how it looks and the words that lead through it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { draw, MILESTONE } from "./finish.mjs";
import { prosePages } from "./prose.mjs";

const escape = (text) =>
  text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const inline = (text) =>
  escape(text.replace(/\s+/g, " ").trim())
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2">$1</a>');

function part(text, pattern, what) {
  const found = text.match(pattern);
  if (!found)
    throw new Error(`The home page needs ${what}, which the README or the changelog no longer has in that form`);
  return found[1];
}

const items = (list) => list.split(/^- /m).slice(1);

export function words(latest) {
  const { readme } = latest.texts;
  const pages = Object.fromEntries(
    prosePages(latest.texts, { base: latest.docs, tag: latest.tag }).map((p) => [p.slug, p.body]),
  );
  return {
    claim: part(readme, /^### (.+)$/m, "the line under the logo"),
    lead: part(readme, /^### .+\n\n(.+)$/m, "the sentence after that line"),
    steps: pages["quick-start"]
      .split(/^\*\*\d+\. /m)
      .slice(1, 5)
      .map((text) => ({ what: text.match(/^(.+?)\*\*/)[1], command: text.match(/```bash\n(.+)\n```/)?.[1] })),
    does: items(part(pages.changelog, /### What it does\n\n([\s\S]+?)\n\n###/, "the list of what it does")),
    limits: items(part(pages.changelog, /### Known limits\n\n([\s\S]+?)\s*(?:\n#|$(?![\s\S]))/, "the known limits")),
    alt: Object.fromEntries(
      [...readme.matchAll(/screenshots\/(\w+)-light\.png" alt="([^"]+)"/g)].map(([, name, alt]) => [name, alt]),
    ),
  };
}

const CSS = readFileSync(join(import.meta.dirname, "src/home.css"), "utf8");
const GITHUB = "https://github.com/thanhtham010891/orylunex";
const icon = (paths) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>`;
const SUN = icon(
  '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
);
const MOON = icon('<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>');

/** The same picture for each theme; the browser loads only the one it shows. */
const both = (light, dark, rest) =>
  `<img class="light" src="${light}" ${rest}><img class="dark" src="${dark}" ${rest}>`;

const header = (latest, base) => `<header><div class="full">
<a class="logo" href="${base}/" aria-label="Orylunex, home page">${both(`${base}/brand/orylunex-logo.svg`, `${base}/brand/orylunex-logo-dark.svg`, 'alt="" width="111" height="32"')}</a>
<nav aria-label="Main"><a href="${latest.docs}/">Docs</a><a href="${latest.docs}/changelog/">Changelog</a></nav>
<div class="end"><a class="version" href="${GITHUB}/releases">${latest.version} beta</a><a href="${GITHUB}">GitHub</a>
<button type="button" id="theme" aria-label="Light or dark">${MOON}${SUN}</button></div></div></header>`;

const footer = (
  latest,
) => `<footer><div class="full"><span>Orylunex ${latest.version} is a beta, under the <a href="${GITHUB}/blob/${latest.tag}/LICENSE">Apache License 2.0</a>.</span>
<a href="${latest.docs}/">Docs</a><a href="${latest.docs}/changelog/">Changelog</a><a href="${latest.docs}/security/">Security</a><a href="${GITHUB}/releases">Releases</a><a href="${GITHUB}">GitHub</a></div></footer>`;

/** A proposal of an agent as the app shows it, for the project of the plan above. */
const PROPOSAL = `<div class="card"><p class="from"><b>pm-bot proposes a change of tasks: #12 Website goes live</b>, Dec 24, 2026, 4:00 PM</p>
<p>The checkout needs three more days.</p>
<div class="change"><span class="chip">${MILESTONE} Milestone</span> <b>#12 Website goes live</b><p>Due: <s>Jan 11, 2027</s> → <b>Jan 14, 2027</b></p></div>
<div class="answer"><button type="button" data-answer="Sent back">Send back</button><button type="button" class="main" data-answer="Approved">Approve</button></div></div>
<p class="note">An example, with the sample project.</p>`;

function main(w, latest, base) {
  const shot = (name) =>
    `<div class="shot">${both(`${base}/assets/screenshots/${name}-light.png`, `${base}/assets/screenshots/${name}-dark.png`, `alt="${w.alt[name]}" width="2720" height="1700" loading="lazy"`)}</div>`;
  const install = w.steps[0].command;
  const steps = w.steps.map(
    ({ what, command }) =>
      `<i># ${escape(what.replace(/<(http[^>]+)>/, "$1"))}</i>${command ? `\n${escape(command)}` : ""}`,
  );
  const does = (text) => {
    const [, name, rest] = inline(text).match(/^<b>(.*?)<\/b>:? ([\s\S]+)$/);
    return `<li><b>${name}</b><span>${rest}</span></li>`;
  };
  return `<main>
<div class="left"><h1>${escape(w.claim)}</h1><p class="lead">${inline(w.lead)}</p>
<div class="command"><code tabindex="0">${escape(install)}</code><button type="button" data-copy="${escape(install)}">Copy</button></div>
<div class="go"><a href="${latest.docs}/">Read the docs</a><a href="#start">Quick start</a></div>
<nav aria-label="On this page"><a href="#plan" aria-current="true">What delays the project</a><a href="#views">Four views</a><a href="#agents">AI agents</a><a href="#start">On your own machine</a><a href="#does">Features and limits</a></nav></div>
<div class="right">
<section id="plan" aria-label="What delays the project">${draw()}</section>
<section id="views"><h2>The same plan as a list, a board, a timeline or a calendar</h2><p class="lede">Each project has its own statuses. Orylunex adds recurring tasks for you, and brings back a task on hold on the day you choose.</p>${shot("timeline")}${shot("board")}</section>
<section id="agents"><h2>AI agents can work on the plan, and ask you before they move a milestone</h2><p class="lede">Connect Claude Code, Claude Desktop or another AI program. It reads the tasks, adds and updates them, and writes comments. It only sees the projects you choose.</p>${PROPOSAL}<a class="more" href="${latest.docs}/ai-agents/">How to add an agent</a></section>
<section id="start"><h2>It runs on your own machine</h2><p class="lede">You install one program. Your data stays in <code>~/.orylunex</code>, and <code>orylunex backup</code> copies the database while the server runs.</p><pre tabindex="0">${steps.join("\n\n")}</pre><a class="more" href="${latest.docs}/quick-start/">The whole quick start</a></section>
<section id="does"><h2>What it does</h2><ul class="does">${w.does.map(does).join("")}</ul><h2>What it does not do</h2><ul class="limits">${w.limits.map((l) => `<li>${inline(l)}</li>`).join("")}</ul></section>
</div></main>`;
}

// Before anything is drawn, and with the key the documentation uses: a choice made here holds there too.
const THEME = `{const saved = localStorage.getItem("starlight-theme");
document.documentElement.dataset.theme = saved || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");}`;

const SCRIPT = `
document.getElementById("theme").addEventListener("click", () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("starlight-theme", root.dataset.theme);
});
for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "Copied";
    } catch {
      getSelection().selectAllChildren(button.previousElementSibling);
      button.textContent = "Selected";
    }
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
}
for (const button of document.querySelectorAll("[data-answer]")) {
  button.addEventListener("click", () => {
    const told = document.createElement("p");
    told.setAttribute("role", "status");
    told.tabIndex = -1;
    told.textContent = button.dataset.answer;
    button.parentElement.replaceChildren(told);
    told.focus();
  });
}
const links = [...document.querySelectorAll(".left nav a")];
const parts = links.map((link) => document.querySelector(link.hash));
const mark = () => {
  const end = innerHeight + scrollY >= document.documentElement.scrollHeight - 2 && scrollY > 0;
  const current = end ? parts.length - 1 : Math.max(0, parts.findLastIndex((part) => part.getBoundingClientRect().top < 200));
  links.forEach((link, i) => (i === current ? link.setAttribute("aria-current", "true") : link.removeAttribute("aria-current")));
};
addEventListener("scroll", () => requestAnimationFrame(mark), { passive: true });
mark();
`;

export function homePage(latest, { base, site, missing = false }) {
  const w = words(latest);
  const lost = `<main class="missing"><h1>This page is not here</h1><div class="go"><a href="${latest.docs}/">Documentation</a><a href="${base}/">Home page</a></div></main>`;
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${missing ? "Not found: Orylunex" : `Orylunex: ${escape(w.claim)}`}</title>
<meta name="description" content="${escape(w.lead)}">
${
  missing
    ? '<meta name="robots" content="noindex">'
    : `<link rel="canonical" href="${site}/">
<meta property="og:title" content="Orylunex"><meta property="og:description" content="${escape(w.lead)}">
<meta property="og:image" content="${site}/assets/screenshots/timeline-light.png">`
}
<link rel="icon" href="${base}/brand/icon.svg">
<link rel="preload" href="${base}/brand/inter.woff2" as="font" type="font/woff2" crossorigin>
<script>${THEME}</script>
<style>${CSS.replaceAll("url(brand/", `url(${base}/brand/`)}</style>
</head>
<body>
${header(latest, base)}
${missing ? lost : main(w, latest, base)}
${footer(latest)}
<script>${SCRIPT}</script>
${missing ? "" : `<script type="module">import { start } from "${base}/brand/finish.js"; start(document.getElementById("plan"));</script>`}
</body>
</html>
`;
}
