// Cuts the README, the changelog and the security page of one version into pages of the website, word for word.
// Only the layout changes: links lead to the pages, folded parts are open, and GitHub's notes are Starlight's.
import GithubSlugger from "github-slugger";

// Parts of a section of the README that are a page of their own. A section not named here is a page anyway.
const OWN_PAGE = {
  "In the background": "maintenance",
  Later: "maintenance",
  "Go back to an older version": "maintenance",
  "A team of agents (experimental)": "agent-team",
};
const TITLES = { maintenance: "Maintenance", index: "Overview", settings: "Configuration" };
const NOTES = {
  NOTE: "note",
  TIP: "tip",
  IMPORTANT: "note[Important]",
  WARNING: "caution[Warning]",
  CAUTION: "danger[Caution]",
};
const REPOSITORY = "https://github.com/thanhtham010891/orylunex";

/** Calls `change` on the text between the blocks of code, which stay as they are. */
export function outsideCode(text, change) {
  return text
    .split(/(^```[^\n]*\n[\s\S]*?^```$)/m)
    .map((part, i) => (i % 2 ? part : change(part)))
    .join("");
}

/** A picture for each theme, as Starlight's own switch chooses between them, not the system. */
export const picture = (light, dark, alt) =>
  [
    [light, "dark:sl-hidden"],
    [dark, "light:sl-hidden"],
  ]
    .map(([src, hidden]) => `<img class="shot ${hidden}" src="${src}" alt="${alt}" loading="lazy">`)
    .join("");

function pictures(text) {
  return text.replace(/<picture>([\s\S]*?)<\/picture>/g, (_all, inside) => {
    const dark = inside.match(/srcset="([^"]+)"/)[1];
    const [, light, alt] = inside.match(/<img src="([^"]+)" alt="([^"]*)"/);
    return picture(light, dark, alt);
  });
}

function notes(text) {
  return text.replace(/^> \[!(\w+)\]\n((?:^>.*\n?)+)/gm, (_all, kind, lines) => {
    return `:::${NOTES[kind]}\n${lines.replace(/^> ?/gm, "").trim()}\n:::\n`;
  });
}

const unfolded = (text) =>
  text.replace(/<details>\s*<summary><b>(.*?)<\/b><\/summary>\s*(?:<br>)?/g, "### $1\n\n").replace(/<\/details>/g, "");

/** The headings of a text, each with what follows it up to the next; the first has no title. */
function sections(text) {
  const found = [{ level: 0, title: "", body: "" }];
  let code = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) code = !code;
    const heading = !code && line.match(/^(#{1,6}) (.+)$/);
    if (heading) found.push({ level: heading[1].length, title: heading[2], body: "" });
    else found.at(-1).body += `${line}\n`;
  }
  return found;
}

function readmePages(readme) {
  // The head of the page on GitHub: the logo, the badges and links to its parts. Of it, only the screenshot stays.
  const [head, rest] =
    readme.split(/^<\/div>\n/m, 2).length === 2 ? readme.split(/^<\/div>\n([\s\S]*)/m) : ["", readme];
  const shot = head.match(/<picture>(?:(?!<\/picture>)[\s\S])*screenshots[\s\S]*?<\/picture>/)?.[0] ?? "";
  const pages = new Map([["index", { slug: "index", title: TITLES.index, body: "" }]]);
  const anchors = new Map();
  const names = new GithubSlugger();
  let main = "index";
  for (const { level, title, body } of sections(unfolded(rest))) {
    const anchor = title && names.slug(title);
    let slug = main;
    if (level === 2) slug = main = anchor;
    if (level > 2 && OWN_PAGE[title]) slug = OWN_PAGE[title];
    const first = !pages.has(slug);
    if (first) pages.set(slug, { slug, title: TITLES[slug] ?? title, body: "" });
    const page = pages.get(slug);
    const isTitle = title === page.title || anchor === slug;
    if (title && !isTitle) page.body += `\n${"#".repeat(Math.max(2, level - 1))} ${title}\n`;
    page.body += body;
    if (title) anchors.set(anchor, isTitle ? slug : `${slug}#${anchor}`);
  }
  pages.get("index").body = `${pages
    .get("index")
    .body.trim()
    .replace(/\n\n/, () => `\n\n${shot}\n\n`)}\n`;
  return { pages: [...pages.values()], anchors };
}

function wholePage(text, slug, title) {
  const names = new GithubSlugger();
  const anchors = new Map();
  let body = "";
  for (const part of sections(text)) {
    const anchor = part.title && names.slug(part.title);
    if (part.level === 1) anchors.set(anchor, slug);
    else if (part.title) {
      anchors.set(anchor, `${slug}#${anchor}`);
      body += `${"#".repeat(part.level)} ${part.title}\n`;
    }
    body += part.body;
  }
  return { pages: [{ slug, title, body: body.trimStart() }], anchors };
}

/** `base`: the address of this version's pages; `tag`: where its files are on GitHub. */
/** The first sentences of a page, as plain text for search engines. Empty for a page that starts with a table or code. */
export function summary(body, max = 160) {
  const first = body
    .replace(/^:::[\s\S]*?^:::$/gm, "")
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .find((block) => block && !/^(#|!|<|\||```|[-*] |\d+\. |>)/.test(block));
  const text = (first ?? "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*|`/g, "")
    .replace(/\s+/g, " ");
  return text.length <= max ? text : `${text.slice(0, max - 1).replace(/\s+\S*$/, "")}…`;
}

export function prosePages({ readme, changelog, security }, { base, tag }) {
  const files = {
    "README.md": readmePages(readme),
    "CHANGELOG.md": wholePage(changelog, "changelog", "Changelog"),
    "SECURITY.md": wholePage(security, "security", "Security"),
  };
  const address = (place) => {
    const [slug, anchor] = place.split("#");
    return `${base}/${slug === "index" ? "" : `${slug}/`}${anchor ? `#${anchor}` : ""}`;
  };
  const tops = { "README.md": "index", "CHANGELOG.md": "changelog", "SECURITY.md": "security" };
  const resolve = (target, from) => {
    if (/^[a-z]+:/.test(target)) return target;
    const [path, anchor] = target.split("#");
    const file = path || from;
    if (!files[file]) return `${REPOSITORY}/blob/${tag}/${file}`;
    const place = anchor ? files[file].anchors.get(anchor) : tops[file];
    if (!place) throw new Error(`${from} of ${tag} links to ${target}, which is nowhere`);
    return address(place);
  };
  return Object.entries(files).flatMap(([from, { pages }]) =>
    pages.map((page) => ({
      ...page,
      body: outsideCode(page.body, (text) =>
        notes(pictures(text))
          .replace(/\]\(([^)\s]+)\)/g, (_all, target) => `](${resolve(target, from)})`)
          .replace(/src="assets\//g, `src="${base}/assets/`),
      ),
    })),
  );
}
