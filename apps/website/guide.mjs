// The guide: pages written for the website, in guide/. A page takes the place of the one cut from the README of the same
// name; order.json says in which part of the menu each is.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import GithubSlugger from "github-slugger";
import { outsideCode, picture } from "./prose.mjs";

export function readGuide(folder) {
  if (!existsSync(join(folder, "order.json"))) return undefined;
  const names = readdirSync(folder).filter((name) => name.endsWith(".md"));
  return {
    order: JSON.parse(readFileSync(join(folder, "order.json"), "utf8")),
    files: Object.fromEntries(names.map((n) => [n.slice(0, -3), readFileSync(join(folder, n), "utf8")])),
    images: join(folder, "images"),
  };
}

function page(slug, text, base) {
  const [, head, rest] = text.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/) ?? [];
  const said = (key) => head?.match(new RegExp(`^${key}: (.+)$`, "m"))?.[1];
  if (!said("title")) throw new Error(`guide/${slug}.md does not begin with its title`);
  const body = outsideCode(rest, (part) =>
    part
      // Two pictures, one for each theme: the text names the light one.
      .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_all, alt, file) => {
        const light = file.startsWith("/") ? base + file : `${base}/${file.replace(/^images/, "guide")}`;
        return picture(light, light.replace("-light.", "-dark."), alt);
      })
      .replace(/\]\(([\w-]+)\.md(#[\w-]+)?\)/g, (_all, to, anchor = "") => {
        return `](${base}/${to === "index" ? "" : `${to}/`}${anchor})`;
      })
      .replace(/\]\((\/[^)]*)\)/g, (all, to) => (to.startsWith(`${base}/`) ? all : `](${base}${to})`)),
  );
  return { slug, title: said("title"), menu: said("sidebar"), body: body.trimStart() };
}

/** The headings of a page, as the addresses of its parts. */
function parts(body) {
  const names = new GithubSlugger();
  const found = new Set();
  outsideCode(body, (text) => {
    for (const [, title] of text.matchAll(/^#{2,6} (.+)$/gm)) found.add(names.slug(title));
    return text;
  });
  return found;
}

/** The pages of a version with those of its guide, and the groups of the menu; `cut`: those cut from its README. */
export function guidePages(guide, cut, base) {
  const about = ["changelog", "security"];
  if (!guide) return { prose: cut, groups: [{ label: "Guide", pages: cut.filter((p) => !about.includes(p.slug)) }] };
  const written = Object.entries(guide.files).map(([slug, text]) => page(slug, text, base));
  const replaced = new Map(written.map((p) => [`${base}/${p.slug === "index" ? "" : `${p.slug}/`}`, parts(p.body)]));
  // A link to a part of a README page that the guide wrote anew leads to the page, when it has no such part.
  const kept = cut
    .filter((p) => !guide.files[p.slug])
    .map((p) => ({
      ...p,
      body: p.body.replace(/\]\(([^)#\s]+)#([^)]+)\)/g, (all, to, part) =>
        replaced.has(to) && !replaced.get(to).has(part) ? `](${to})` : all,
      ),
    }));
  const prose = [...written, ...kept];
  const listed = guide.order.flatMap((group) => group.pages);
  const lost = prose.filter((p) => !about.includes(p.slug) && !listed.includes(p.slug)).map((p) => p.slug);
  if (lost.length) throw new Error(`Not in guide/order.json: ${lost.join(", ")}`);
  const groups = guide.order.map(({ label, pages }) => ({
    label,
    pages: pages.map((slug) => {
      const found = prose.find((p) => p.slug === slug);
      if (!found) throw new Error(`guide/order.json names ${slug}, which is no page`);
      return found;
    }),
  }));
  return { prose, groups };
}
