// Builds the website into dist/: the home page, and the documentation of each version, from what that version holds.
//
//   pnpm install && pnpm run build && pnpm run preview
//
// Words and pictures come from the tag of a version, not from the working copy: its README, changelog, security page,
// screenshots, and what its code says of its commands, MCP tools and API. How they look comes from this folder, so an
// old version gets the new looks. Only the guide is found another way. Nothing else can get in: SOURCES and the guide
// are all that is read.
//
// The guide (guide/, this folder) of the newest version is that of the working copy, so a correction needs no release. An
// old version keeps the guide as it was just before the next line began. So what a coming version does differently is
// written on the branch of that release, and reaches main with it, not before.
//
// Needs git with the tags, uv, and Node.js. ORYLUNEX_SITE_TAGS names the released tags, for the workflow that publishes
// the site: a tag whose release is still a draft must not show. By default, every tag is taken.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { homePage } from "./home.mjs";
import { guidePages, readGuide } from "./guide.mjs";
import { brokenLinks } from "./links.mjs";
import { prosePages, summary } from "./prose.mjs";
import { apiPages, commandsPage, toolsPage } from "./reference.mjs";
import { newestOfEachLine } from "./versions.mjs";

const here = import.meta.dirname;
const repository = join(here, "../..");
const work = join(here, ".work");
const dist = join(here, "dist");
const SITE = process.env.ORYLUNEX_SITE_URL ?? "https://thanhtham010891.github.io/orylunex";
const base = new URL(SITE).pathname.replace(/\/$/, "");
const SOURCES = {
  readme: "README.md",
  changelog: "CHANGELOG.md",
  security: "SECURITY.md",
  api: "apps/server/tests/snapshots/openapi.json",
};

const run = (command, args, options = {}) =>
  execFileSync(command, args, { cwd: repository, encoding: "utf8", maxBuffer: 1 << 28, ...options });
const write = (file, text) => {
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, text);
};

/** The guide as it was at a commit, or undefined when there was none yet. */
function guideAt(commit, line) {
  if (!run("git", ["ls-tree", commit, "apps/website/guide/"])) return undefined;
  const folder = join(work, line, "guide");
  mkdirSync(folder, { recursive: true });
  run("tar", ["-x", "-C", folder], {
    input: run("git", ["archive", commit, "apps/website/guide"], { encoding: "buffer" }),
  });
  return readGuide(join(folder, "apps/website/guide"));
}

function read({ line, tag, version, guideAt: commit }) {
  const docs = `${base}/docs/${line}`;
  const code = join(work, line, "code");
  mkdirSync(code, { recursive: true });
  run("tar", ["-x", "-C", code], { input: run("git", ["archive", tag], { encoding: "buffer" }) });
  const texts = Object.fromEntries(
    Object.entries(SOURCES).map(([k, file]) => [k, run("git", ["show", `${tag}:${file}`])]),
  );
  const said = JSON.parse(
    run(
      "uv",
      [
        "run",
        "--quiet",
        "--locked",
        "--no-dev",
        "--package",
        "orylunex",
        "--extra",
        "mcp",
        "python",
        join(here, "reference.py"),
      ],
      {
        cwd: code,
        env: { ...process.env, VIRTUAL_ENV: "" },
      },
    ),
  );
  const reference = [commandsPage(said.command), toolsPage(said.tools), ...apiPages(JSON.parse(texts.api), docs)];
  const guide = commit ? guideAt(commit, line) : readGuide(join(here, "guide"));
  return {
    line,
    tag,
    version,
    docs,
    texts,
    assets: join(code, "assets"),
    guide,
    ...guidePages(guide, prosePages(texts, { base: docs, tag }), docs),
    reference,
  };
}

const API = "HTTP API"; // The part of the menu the guide may add pages to.
const link = (page) => ({ label: page.menu ?? page.title, link: page.slug === "index" ? "/" : `/${page.slug}/` });

function buildDocs(version, versions) {
  const { line, docs, prose, reference, groups, guide } = version;
  const latest = versions[0];
  const folder = join(work, line);
  for (const { slug, title, body } of [...prose, ...reference]) {
    const banner =
      version === latest
        ? ""
        : `banner:\n  content: ${JSON.stringify(
            `This is Orylunex ${line}. The latest version is <a href="${latest.docs}/">${latest.line}</a>.`,
          )}\n`;
    const about = summary(body);
    // As a tag of its own: the theme would show a `description` above the paragraph it comes from.
    const description = about
      ? `head:\n  - tag: meta\n    attrs: { name: description, content: ${JSON.stringify(about)} }\n`
      : "";
    write(
      join(folder, "pages", `${slug}.md`),
      `---\ntitle: ${JSON.stringify(title)}\n${description}${banner}---\n\n${body}`,
    );
  }
  cpSync(version.assets, join(folder, "public", "assets"), { recursive: true });
  cpSync(join(repository, "assets"), join(folder, "public", "brand"), {
    recursive: true,
    filter: (file) => !file.includes("screenshots"),
  });
  cpSync(join(here, "src/icon.svg"), join(folder, "public/brand/icon.svg"));
  if (guide) cpSync(guide.images, join(folder, "public/guide"), { recursive: true });
  const about = ["changelog", "security"];
  const sidebar = [
    ...groups.filter((g) => g.label !== API).map(({ label, pages }) => ({ label, items: pages.map(link) })),
    { label: "Reference", items: reference.filter((p) => !p.group).map(link) },
    {
      label: API,
      items: [
        ...groups.filter((g) => g.label === API).flatMap((g) => g.pages),
        ...reference.filter((p) => p.group),
      ].map(link),
    },
    { label: "About this version", items: prose.filter((p) => about.includes(p.slug)).map(link) },
  ];
  run(join(here, "node_modules/.bin/astro"), ["build"], {
    cwd: here,
    stdio: ["ignore", "ignore", "inherit"],
    env: {
      ...process.env,
      ASTRO_TELEMETRY_DISABLED: "1",
      ORYLUNEX_DOCS: JSON.stringify({
        site: new URL(SITE).origin,
        home: `${base}/`,
        base: docs,
        folder,
        out: join(dist, "docs", line),
        sidebar,
        old: version !== latest,
        line,
        versions: versions.map((v) => ({
          line: v.line,
          version: v.version,
          docs: v.docs,
          pages: [...v.prose, ...v.reference].map((p) => p.slug),
        })),
      }),
    },
  });
  // Astro leaves out a mark it does not know without a word, and these notes warn of real dangers.
  for (const { slug, body } of [...prose, ...reference]) {
    const html = readFileSync(join(dist, "docs", line, slug === "index" ? "" : slug, "index.html"), "utf8");
    const count = (text, pattern) => (text.match(pattern) ?? []).length;
    if (count(html, /<aside [^>]*starlight-aside/g) !== count(body, /^:::\w+/gm)) {
      throw new Error(`Page ${slug} of ${line} lost a note`);
    }
  }
}

const redirect = (to) => `<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Orylunex</title>
<script>location.replace(${JSON.stringify(to)} + location.hash)</script><meta http-equiv="refresh" content="0; url=${to}">
<link rel="canonical" href="${new URL(to, SITE).href}"><a href="${to}">${to}</a></html>
`;

const tags = (process.env.ORYLUNEX_SITE_TAGS ?? run("git", ["tag", "--list", "v*"])).split(/\s+/).filter(Boolean);
rmSync(work, { recursive: true, force: true });
rmSync(dist, { recursive: true, force: true });
const versions = newestOfEachLine(tags).map((v) => read(v));
for (const version of versions) {
  console.log(`Orylunex ${version.version}: ${version.prose.length + version.reference.length} pages`);
  buildDocs(version, versions);
}
const [latest] = versions;
for (const { slug } of [...latest.prose, ...latest.reference]) {
  const path = slug === "index" ? "" : `${slug}/`;
  write(join(dist, "docs", "latest", path, "index.html"), redirect(`${latest.docs}/${path}`));
}
write(join(dist, "docs", "index.html"), redirect(`${latest.docs}/`));
cpSync(join(work, latest.line, "public"), dist, { recursive: true });
for (const [name, file] of [
  ["inter", "inter/files/inter-latin-opsz-normal"],
  ["mono", "jetbrains-mono/files/jetbrains-mono-latin-wght-normal"],
]) {
  cpSync(join(here, `node_modules/@fontsource-variable/${file}.woff2`), join(dist, "brand", `${name}.woff2`));
}
// Their license wants to be with every copy.
for (const name of ["inter", "jetbrains-mono"]) {
  cpSync(join(here, `node_modules/@fontsource-variable/${name}/LICENSE`), join(dist, "brand", `${name}-LICENSE.txt`));
}
cpSync(join(here, "finish.mjs"), join(dist, "brand/finish.js"));
write(join(dist, "index.html"), homePage(latest, { base, site: SITE }));
write(join(dist, "404.html"), homePage(latest, { base, site: SITE, missing: true }));
write(join(dist, ".nojekyll"), "");
rmSync(work, { recursive: true, force: true });
const broken = brokenLinks(dist, base);
if (broken.length) throw new Error(`Links that lead nowhere:\n${broken.join("\n")}`);
console.log(`Built ${dist}`);
