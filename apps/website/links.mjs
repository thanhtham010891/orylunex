// Every link of the built site to itself must lead to a page, and to a part of it that is there.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";

export function brokenLinks(dist, base) {
  const pages = readdirSync(dist, { recursive: true }).filter((f) => f.endsWith(".html"));
  const ids = new Map();
  const idsOf = (file) => {
    if (!ids.has(file))
      ids.set(file, new Set([...readFileSync(file, "utf8").matchAll(/\sid="([^"]+)"/g)].map((m) => m[1])));
    return ids.get(file);
  };
  const broken = new Set();
  for (const page of pages) {
    const html = readFileSync(join(dist, page), "utf8");
    // An address that starts nowhere: a link of the guide that was not understood.
    for (const [, address] of html.matchAll(/\s(?:href|src)="([^"]*)"/g)) {
      if (!/^(#|\/|[a-z][a-z0-9+.-]*:)/i.test(address)) broken.add(`${page}: ${address} is relative`);
    }
    for (const [, address] of html.matchAll(/\s(?:href|src|srcset|value)="([^"]*)"/g)) {
      if (!address.startsWith("#") && !address.startsWith("/")) continue;
      const [path, anchor] = address.replace(/&#38;|&amp;/g, "&").split("#");
      let file = path ? join(dist, relative(base || "/", path)) : join(dist, page);
      if (path && !path.startsWith(`${base}/`)) broken.add(`${page}: ${address} is outside the site`);
      else {
        if (!/\.\w+$/.test(file)) file = join(file, "index.html");
        if (!existsSync(file)) broken.add(`${page}: ${address}`);
        else if (anchor && !idsOf(file).has(decodeURIComponent(anchor)))
          broken.add(`${page}: ${address} has no such part`);
      }
    }
  }
  return [...broken].sort();
}
