/** The newest release of each line (0.1, 0.2, …), the newest line first. What is no release, such as v1.0.0-rc1, is out.
 * `guideAt`: the commit an old line has its guide from, the one before the next line began. The newest line has none. */
export function newestOfEachLine(tags) {
  const lines = new Map();
  const order = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
  for (const tag of tags) {
    const found = tag.match(/^v(\d+)\.(\d+)\.(\d+)$/);
    if (!found) continue;
    const parts = found.slice(1).map(Number);
    const line = `${parts[0]}.${parts[1]}`;
    const known = lines.get(line);
    const first = !known || order(parts, known.first.parts) < 0 ? { tag, parts } : known.first;
    const newest = !known || order(parts, known.parts) > 0 ? { line, tag, version: tag.slice(1), parts } : known;
    lines.set(line, { ...newest, first });
  }
  if (!lines.size) throw new Error("There is no released version: fetch the tags (git fetch --tags)");
  return [...lines.values()]
    .sort((a, b) => order(b.parts, a.parts))
    .map((v, i, all) => ({ ...v, guideAt: i ? `${all[i - 1].first.tag}^` : undefined }));
}
