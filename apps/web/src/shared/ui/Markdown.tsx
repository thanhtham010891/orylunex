import { createContext, useContext, type ReactNode } from "react";
import { Link } from "react-router";
import ReactMarkdown, { type Components, type ExtraProps, type Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import { fileIdOf, type ShowFile } from "../lib/fileLinks";
import { AGENT_MENTION, MENTION } from "../lib/mentions";

/** "proposal 4" in a text of an agent: the decision of a PM with that number. */
const PROPOSAL_MENTION = /(?<![\p{L}\p{N}_])proposal ([1-9][0-9]{0,8})(?![\p{L}\p{N}_])/giu;

/** A node of the markdown tree, as far as finding mentions needs it. */
type MdNode = { type: string; value?: string; children?: MdNode[]; data?: object };

/**
 * Splits a text at each `#12`, `@7` and `proposal 4`, which become spans that carry their number. Both are found in the whole text,
 * as the server reads it: `#12@7` names task 12 only, since `@7` there follows a digit.
 */
function split(value: string): MdNode[] {
  const found = [
    ...[...value.matchAll(MENTION)].map((m) => ({ m, property: "dataMention" })),
    ...[...value.matchAll(AGENT_MENTION)].map((m) => ({ m, property: "dataAgent" })),
    ...[...value.matchAll(PROPOSAL_MENTION)].map((m) => ({ m, property: "dataProposal" })),
  ].sort((a, b) => a.m.index - b.m.index);
  const parts: MdNode[] = [];
  let at = 0;
  for (const { m, property } of found) {
    if (m.index < at) continue;
    if (m.index > at) parts.push({ type: "text", value: value.slice(at, m.index) });
    parts.push({
      type: "mention",
      children: [{ type: "text", value: m[0] }],
      data: { hName: "span", hProperties: { [property]: m[1] } },
    });
    at = m.index + m[0].length;
  }
  if (at < value.length) parts.push({ type: "text", value: value.slice(at) });
  return parts;
}

/**
 * Turns each `#12` of the text into a span that `MentionContext` renders, and each
 * `@7` into one that `AgentContext` renders. Code is a node of its own, so is never read, and a link's text stays as
 * written.
 */
function remarkMentions() {
  const visit = (node: MdNode) => {
    if (!node.children || node.type === "link" || node.type === "linkReference") return;
    node.children = node.children.flatMap((child): MdNode[] => {
      if (child.type !== "text" || !child.value) {
        visit(child);
        return [child];
      }
      const parts = split(child.value);
      return parts.length === 1 && parts[0]?.type === "text" ? [child] : parts;
    });
  };
  return (tree: MdNode) => visit(tree);
}

// GitHub's flavor on top of standard markdown: bare links, task lists, tables, strikethrough; and mentions of tasks.
const PLUGINS = [remarkGfm, remarkMentions];
type Plugin = NonNullable<Options["remarkPlugins"]>[number];

type Element = NonNullable<ExtraProps["node"]>;
type Child = Element["children"][number];

/** Text of a node, without the lists nested in it: the name of a task-list item. */
function ownText(node: Element | Child | undefined): string {
  if (!node) return "";
  if (node.type === "text") return node.value;
  if (node.type !== "element" || node.tagName === "ul" || node.tagName === "ol") return "";
  return node.children.map(ownText).join("");
}

// Only web and mail addresses stay links, and those of files (`attachment:12`), which `FileContext` shows; anything else
// (relative paths, other schemes) is shown as its text.
const urlTransform = (url: string) => (/^(https?:|mailto:)/i.test(url) || fileIdOf(url) ? url : undefined);

/** What task-list checkboxes may do: `onToggle` gets the offset of the item's marker in the text. */
type TaskList = { onToggle?: (offset: number, checked: boolean) => void; busy?: boolean };
// Marked pure: a call Rollup cannot see through would keep this module, and the markdown library with it, in the first
// visit, which only reaches it through the tasks barrel.
const TaskListContext = /* @__PURE__ */ createContext<TaskList>({});
const ItemContext = /* @__PURE__ */ createContext<{ offset?: number; name: string }>({ name: "" });
/** How a mention of task `id` is shown; without one it stays the text `#12`. */
type Mention = ((id: number) => ReactNode) | undefined;
const MentionContext = /* @__PURE__ */ createContext<Mention>(undefined);

/** The name of agent `id`, when known; without one `@7` stays as written. */
type AgentName = ((id: number) => string | undefined) | undefined;
const AgentContext = /* @__PURE__ */ createContext<AgentName>(undefined);

/** Whether `proposal 4` links to it: in the texts of agents only. */
const ProposalContext = /* @__PURE__ */ createContext(false);

/** How a file named as `[name](attachment:12)` is shown; without one, only its name is. */
const FileContext = /* @__PURE__ */ createContext<ShowFile | undefined>(undefined);

function FileSpan({ id, picture = false, children }: { id: number; picture?: boolean; children?: ReactNode }) {
  const file = useContext(FileContext);
  return file ? file(id, children, picture) : <span>{children}</span>;
}

function AgentSpan({ id, children }: { id: number; children?: ReactNode }) {
  const name = useContext(AgentContext)?.(id);
  return name ? (
    <span className="font-medium" title={`@${id}`}>
      @{name}
    </span>
  ) : (
    <span>{children}</span>
  );
}

function ProposalSpan({ id, children }: { id: number; children?: ReactNode }) {
  return useContext(ProposalContext) ? <Link to={`/proposals/${id}`}>{children}</Link> : <span>{children}</span>;
}

function MentionSpan({ id, children }: { id: number; children?: ReactNode }) {
  const mention = useContext(MentionContext);
  return mention ? mention(id) : <span>{children}</span>;
}

function TaskCheckbox({ checked }: { checked: boolean }) {
  const { onToggle, busy } = useContext(TaskListContext);
  const { offset, name } = useContext(ItemContext);
  if (!onToggle || offset === undefined) {
    return <input type="checkbox" checked={checked} disabled aria-label={name} />;
  }
  // aria-disabled rather than disabled while saving: a disabled control loses the keyboard focus.
  return (
    <input
      type="checkbox"
      checked={checked}
      aria-label={name}
      aria-disabled={busy || undefined}
      onChange={() => {
        if (!busy) onToggle(offset, !checked);
      }}
    />
  );
}

// Headings go down two levels: the text sits in a section (h2) of a page whose title is the h1.
const heading =
  (Tag: "h3" | "h4" | "h5" | "h6") =>
  ({ children }: { children?: ReactNode }) => <Tag>{children}</Tag>;

// Defined once: components made on each render would remount the whole text, and a ticked box would lose the focus.
const COMPONENTS: Components = {
  h1: heading("h3"),
  h2: heading("h4"),
  h3: heading("h5"),
  h4: heading("h6"),
  h5: heading("h6"),
  h6: heading("h6"),
  a: ({ href, children }) => {
    const file = fileIdOf(href);
    if (file) return <FileSpan id={file}>{children}</FileSpan>;
    return href ? (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    );
  },
  span: ({ node, children }) => {
    const id = Number(node?.properties.dataMention);
    if (id) return <MentionSpan id={id}>{children}</MentionSpan>;
    const proposal = Number(node?.properties.dataProposal);
    if (proposal) return <ProposalSpan id={proposal}>{children}</ProposalSpan>;
    const agent = node?.properties.dataAgent;
    return agent !== undefined ? <AgentSpan id={Number(agent)}>{children}</AgentSpan> : <span>{children}</span>;
  },
  // Images would load from any address the text names: only their alt text is shown, but for the files of the task.
  img: ({ src, alt }) => {
    const file = fileIdOf(src);
    if (file)
      return (
        <FileSpan id={file} picture>
          {alt}
        </FileSpan>
      );
    return alt ? <span>{alt}</span> : null;
  },
  li: ({ node, className, children }) =>
    className?.includes("task-list-item") ? (
      <li className="task-list-item">
        <ItemContext.Provider value={{ offset: node?.position?.start.offset, name: ownText(node).trim() }}>
          {children}
        </ItemContext.Provider>
      </li>
    ) : (
      <li>{children}</li>
    ),
  input: ({ type, checked }) => (type === "checkbox" ? <TaskCheckbox checked={Boolean(checked)} /> : null),
  // A header row with no text (as in README-style tables) is left out.
  thead: ({ node, children }) => (ownText(node).trim() ? <thead>{children}</thead> : null),
  table: ({ children }) => (
    <div className="md-table">
      <table>{children}</table>
    </div>
  ),
};

/**
 * User text shown as markdown, styled by `.md` in index.css. It renders React
 * elements: raw HTML and images are left out, and only web and mail addresses are links. Task-list checkboxes can be
 * ticked when `onToggle` is given, and are read-only otherwise. A mention of a task (`#12`) is shown by `mention`, one
 * of an agent (`@7`) by its name from `agent`, and a file (`[name](attachment:12)`) by `file`. `byAgent`: an agent
 * wrote it, and `proposal 4` links to that decision of a PM. `plugin`: one more plugin
 * of the markdown, run before the mentions are found; the lines of code are then broken, not scrolled.
 */
export function Markdown({
  text,
  onToggle,
  busy,
  mention,
  agent,
  file,
  byAgent = false,
  plugin,
}: {
  text: string;
  mention?: Mention;
  agent?: AgentName;
  file?: ShowFile;
  byAgent?: boolean;
  plugin?: Plugin;
} & TaskList) {
  return (
    <div className={plugin ? "md md-whole" : "md"}>
      <TaskListContext.Provider value={{ onToggle, busy }}>
        <MentionContext.Provider value={mention}>
          <AgentContext.Provider value={agent}>
            <ProposalContext.Provider value={byAgent}>
              <FileContext.Provider value={file}>
                <ReactMarkdown
                  remarkPlugins={plugin ? [remarkGfm, plugin, remarkMentions] : PLUGINS}
                  components={COMPONENTS}
                  urlTransform={urlTransform}
                  skipHtml
                >
                  {text}
                </ReactMarkdown>
              </FileContext.Provider>
            </ProposalContext.Provider>
          </AgentContext.Provider>
        </MentionContext.Provider>
      </TaskListContext.Provider>
    </div>
  );
}
