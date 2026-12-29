// Shows dist/ at the address it has on the web, on this machine only.
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";

const base = new URL(process.env.ORYLUNEX_SITE_URL ?? "https://thanhtham010891.github.io/orylunex").pathname.replace(
  /\/$/,
  "",
);
const root = join(import.meta.dirname, "dist");
const port = Number(process.env.PORT ?? 4321);
const types = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css",
  ".js": "text/javascript",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".woff2": "font/woff2",
  ".wasm": "application/wasm",
  ".xml": "application/xml",
};

createServer((request, response) => {
  let path;
  try {
    path = normalize(decodeURIComponent(new URL(request.url, "http://localhost").pathname));
  } catch {
    return response.writeHead(400).end();
  }
  if (base && (path === "/" || path === base)) return response.writeHead(302, { location: `${base}/` }).end();
  let file = path.startsWith(`${base}/`) ? join(root, path.slice(base.length)) : "";
  if (file && existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
  const found = file.startsWith(root) && existsSync(file);
  if (!found) file = join(root, "404.html");
  // While the site is built again, nothing is there for a moment.
  if (!existsSync(file)) return response.writeHead(503, { "retry-after": "30" }).end("The site is being built");
  response.writeHead(found ? 200 : 404, { "content-type": types[extname(file)] ?? "application/octet-stream" });
  createReadStream(file)
    .on("error", () => response.destroy())
    .pipe(response);
}).listen(port, "127.0.0.1", () => console.log(`http://127.0.0.1:${port}${base}/`));
