// The pages of the reference, from what the code of one version says of itself: its commands, its MCP tools and its API.
import GithubSlugger from "github-slugger";

/** Text from the code, as Markdown: what is not between backticks holds no HTML and no other mark. */
const plain = (text) =>
  text
    .split(/(`[^`]*`)/)
    .map((part, i) =>
      i % 2
        ? part
        : part
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/([*_~[\]])/g, "\\$1")
            .replace(/:(?=\w)/g, "&#58;"),
    )
    .join("");
const cell = (text) =>
  plain(
    String(text ?? "")
      .replace(/\s+/g, " ")
      .trim(),
  ).replace(/\|/g, "\\|");
const code = (text) => `\`${String(text).replace(/\|/g, "\\|")}\``;
const table = (head, rows) =>
  rows.length
    ? `\n| ${head.join(" | ")} |\n|${head.map(() => "---|").join("")}\n${rows.map((r) => `| ${r.join(" | ")} |`).join("\n")}\n`
    : "";
const sentence = (text) => (/[.:!?]$/.test(text) || !text ? text : `${text}.`);
const upper = (text) => text.charAt(0).toUpperCase() + text.slice(1);

export function commandsPage(root) {
  const show = (command, level) =>
    [
      `\n${"#".repeat(level)} ${command.name}\n`,
      plain(sentence(upper(command.about))),
      `\n\`\`\`text\n${command.usage}\n\`\`\``,
      table(
        ["Option", "Meaning"],
        command.options.map((o) => [o.names.map(code).join(", "), cell(upper(o.help))]),
      ),
      ...command.commands.map((sub) => show(sub, Math.min(level + 1, 4))),
    ].join("\n");
  const general = `What you can type in a terminal after \`orylunex\`. Every command explains itself too: \`orylunex backup --help\`.\n\nThese options hold for every command, and stand before it, as in \`orylunex --db plan.db serve\`.\n${table(
    ["Option", "Meaning"],
    root.options.map((o) => [o.names.map(code).join(", "), cell(upper(o.help))]),
  )}`;
  return {
    slug: "reference/commands",
    title: "Commands",
    body: general + root.commands.map((c) => show(c, 2)).join("\n"),
  };
}

/** The type of a JSON schema in a few words; `link` makes the address of a named one. */
function typeOf(schema, link) {
  if (!schema) return "nothing";
  if (schema.$ref) {
    const name = schema.$ref.split("/").at(-1);
    return link ? `[${name}](${link(name)})` : name;
  }
  if (schema.const !== undefined) return code(JSON.stringify(schema.const));
  if (schema.enum) return schema.enum.map((v) => code(v)).join(" ");
  const options = schema.anyOf ?? schema.oneOf;
  if (options) return [...new Set(options.map((o) => typeOf(o, link)))].join(" or ");
  if (schema.type === "array") return `list of ${typeOf(schema.items ?? {}, link)}`;
  if (Array.isArray(schema.type)) return schema.type.join(" or ");
  return schema.format === "binary" ? "file" : (schema.type ?? "any");
}
const fields = (schema, link) =>
  Object.entries(schema.properties ?? {}).map(([name, s]) => [
    code(name),
    typeOf(s, link),
    schema.required?.includes(name) ? "yes" : "",
    cell(s.description),
  ]);
/** The table without the columns that would be empty. */
function trimmed(head, rows) {
  const kept = head.map((_h, i) => i < 2 || rows.some((r) => r[i]));
  return table(
    head.filter((_h, i) => kept[i]),
    rows.map((r) => r.filter((_c, i) => kept[i])),
  );
}

export function toolsPage(tools) {
  const body = [...tools]
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((tool) => {
      const defs = tool.inputSchema.$defs ?? {};
      const own = (schema) =>
        schema.$ref ? { ...defs[schema.$ref.split("/").at(-1)], ...schema, $ref: undefined } : schema;
      const properties = Object.fromEntries(
        Object.entries(tool.inputSchema.properties ?? {}).map(([k, v]) => [k, own(v)]),
      );
      const rows = fields({ ...tool.inputSchema, properties });
      return `\n## ${tool.name}\n\n${plain(tool.description ?? "")}\n${trimmed(["Argument", "Type", "Required", "Meaning"], rows)}`;
    })
    .join("\n");
  const intro =
    "What an AI agent can do in Orylunex as the project manager (PM) of a project. You do not call these tools: you ask the agent in your own words, and it chooses. Their descriptions are written for the agent, and shown here as it reads them.\n";
  return { slug: "reference/mcp-tools", title: "MCP tools", body: intro + body };
}

export function apiPages(api, base) {
  const names = new GithubSlugger();
  const schemas = api.components.schemas;
  const anchors = new Map(
    Object.keys(schemas)
      .sort()
      .map((name) => [name, names.slug(name)]),
  );
  const link = (name) => `${base}/reference/api/objects/#${anchors.get(name)}`;
  const groups = new Map();
  for (const [path, methods] of Object.entries(api.paths)) {
    const group = path.split("/")[2];
    if (!groups.has(group)) groups.set(group, []);
    for (const [method, operation] of Object.entries(methods)) groups.get(group).push({ method, path, operation });
  }
  const show = ({ method, path, operation }) => {
    const inputs = (operation.parameters ?? []).map((p) => [
      code(p.name),
      p.in,
      typeOf(p.schema, link),
      p.required ? "yes" : "",
      cell(p.description ?? p.schema?.description),
    ]);
    const body = Object.values(operation.requestBody?.content ?? {})[0]?.schema;
    const answers = Object.entries(operation.responses).filter(([status]) => status.startsWith("2"));
    const answer = answers.map(([status, response]) => {
      const schema = Object.values(response.content ?? {})[0]?.schema;
      return `**Answers** ${status}${schema && Object.keys(schema).length ? `: ${typeOf(schema, link)}` : ""}`;
    });
    return [
      `\n## ${operation.summary}\n`,
      `<p class="route"><b data-method="${method}">${method.toUpperCase()}</b> <code>${path}</code></p>\n`,
      plain(operation.description ?? ""),
      trimmed(["Parameter", "In", "Type", "Required", "Meaning"], inputs),
      body ? `\n**Body**: ${typeOf(body, link)}\n` : "",
      answer.join("\n\n"),
    ].join("\n");
  };
  const pages = [...groups].sort().map(([group, operations]) => ({
    slug: `reference/api/${group}`,
    title: upper(group),
    group: "HTTP API",
    body: operations.map(show).join("\n"),
  }));
  const objects = [...anchors.keys()].map((name) => {
    const schema = schemas[name];
    const what = schema.properties
      ? trimmed(["Field", "Type", "Required", "Meaning"], fields(schema, link))
      : typeOf(schema, link);
    return `\n## ${name}\n\n${plain(schema.description ?? "")}\n${what}\n`;
  });
  return [...pages, { slug: "reference/api/objects", title: "Objects", group: "HTTP API", body: objects.join("\n") }];
}
