import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useProjects } from "../features/projects";
import { ColorDot, isOpen, newTaskHref, type Task, useTask, useTasks } from "../features/tasks";
import { mayLeave } from "../shared/lib/popGuard";
import { type ProjectScope, scoped } from "../shared/lib/projectParam";
import { Icon, type IconName } from "../shared/ui/Icon";
import { useProjectShown, VIEWS } from "./projectShown";

interface Item {
  key: string;
  group: (typeof GROUPS)[number];
  label: string;
  to: string;
  icon: ReactNode;
  hint?: string;
  done?: boolean;
}

/** The pages about no project. */
const PAGES: [string, string, IconName][] = [
  ["Home", "/", "home"],
  ["All tasks", "/tasks", "layers"],
  ["Trash", "/trash", "trash"],
  ["Settings", "/settings", "settings"],
  ["New project", "/projects/new", "plus"],
];

/** The pages about the project shown, or Home: its views, and the forms that create in it. */
const inScope = (project: ProjectScope): [string, string, IconName][] => [
  ...VIEWS.map(([label, path, icon]): [string, string, IconName] => [label, scoped(path, project), icon]),
  ["New task", newTaskHref(project), "plus"],
  ["New milestone", newTaskHref(project, "milestone"), "diamond"],
  ["New schedule", scoped("/schedules/new", project), "repeat"],
];

const GROUPS = ["Tasks", "Projects", "Go to"] as const;

/** Case and the way accents were written do not count, as in the server's search. */
const fold = (text: string) => text.toLowerCase().normalize("NFC");

/** The number of a task typed alone, `#77` or `77`; 0 for any other text. */
const numberOf = (text: string) => Number(/^#?([1-9]\d{0,14})$/.exec(text)?.[1] ?? 0);

/** Tasks listed: the latest changed ones, or those the server finds for the text typed. */
const TASKS = 8;

/**
 * Finds a task, a project or a page by a few letters, and opens it (⌘K or Ctrl+K). Tasks come from the server's
 * search, as in the list, and first the one whose number is typed; projects and pages are matched here. Arrows move, Enter opens, Escape closes.
 */
export function CommandPalette({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  /** The key of the option Enter opens. */
  const [active, setActive] = useState<string>();
  const listId = useId();

  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.showModal();
    input.current?.focus();
  }, []);
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 150);
    return () => clearTimeout(timer);
  }, [text]);

  const project = useProjectShown() ?? "none";
  const { data: projects = [] } = useProjects();
  const typed = text.trim();
  const number = numberOf(q);
  const numbered = useTask(number, number > 0);
  // "#77" is that task and nothing else; "77" may be in a title too.
  const tasks = useTasks(
    q ? { q, limit: TASKS } : { sort: "updated_at", order: "desc", limit: TASKS, status: "all" },
    !(number && q.startsWith("#")),
  );
  // What the server answered is about the text typed, not about the one before.
  const asked = q === typed;
  const searching = !asked || tasks.isFetching || numbered.isFetching;
  const found: Task[] = [];
  if (asked && number && numbered.data) found.push(numbered.data);
  if (asked && !tasks.isPlaceholderData) found.push(...(tasks.data?.items ?? []).filter((t) => t.id !== found[0]?.id));
  const wanted = fold(typed);
  const matches = (label: string) => fold(label).includes(wanted);
  const place = project === "none" ? "Home" : projects.find((p) => p.id === project)?.name;

  const items: Item[] = [
    ...found.map((t): Item => ({
      key: `t${t.id}`,
      group: "Tasks",
      // Its number, when that is why it is here.
      label: t.id === number ? `#${t.id} ${t.title}` : t.title,
      to: `/tasks/${t.id}`,
      icon: <Icon name={t.type === "milestone" ? "diamond" : "check"} className="size-4 text-muted" />,
      hint: t.project?.name ?? "Home",
      done: !isOpen(t),
    })),
    ...projects
      .filter((p) => matches(p.name))
      .map((p): Item => ({
        key: `p${p.id}`,
        group: "Projects",
        label: p.name,
        to: `/projects/${p.id}`,
        icon: <ColorDot color={p.color} className="mx-[3px] size-2.5" />,
      })),
    ...[...inScope(project).map((page) => [...page, place] as const), ...PAGES]
      .filter(([label]) => matches(label))
      .map(([label, to, icon, hint]): Item => ({
        key: to,
        group: "Go to",
        label,
        to,
        icon: <Icon name={icon} className="size-4 text-muted" />,
        hint,
      })),
  ];
  // The first option is chosen once, and stays so when the server's answer adds others above it: Enter never opens
  // something else than what was seen. Nothing is chosen while what must come first is on its way.
  const waits = typed ? numberOf(typed) > 0 && (!asked || numbered.isLoading) : tasks.isLoading;
  const current = items.findIndex((item) => item.key === active);
  if (current < 0 && items[0] && !waits) setActive(items[0].key);

  function open(item: Item | undefined) {
    if (!item) return;
    ref.current?.close();
    if (mayLeave(item.to)) void navigate(item.to);
  }

  return (
    <dialog
      ref={ref}
      aria-label="Find a task, a project or a page"
      onClose={onClose}
      className="m-0 h-dvh max-h-none w-screen max-w-none bg-transparent p-0 text-fg"
    >
      <div className="relative mx-auto mt-[12vh] w-[min(560px,calc(100vw-32px))] overflow-hidden rounded-xl border border-line bg-surface shadow-lg">
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Icon name="search" className="size-4 shrink-0 text-muted" />
          <input
            autoFocus
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={items[current] ? `${listId}-${items[current].key}` : undefined}
            aria-label="Find a task, a project or a page"
            placeholder="Find a task, a project or a page…"
            className="h-12 min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted"
            maxLength={100}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setActive(undefined);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                const step = e.key === "ArrowDown" ? 1 : -1;
                const from = Math.max(current, step < 0 ? 0 : -1);
                setActive(items[(from + step + items.length) % items.length]?.key);
              } else if (e.key === "Enter") {
                e.preventDefault();
                open(items[current]);
              }
            }}
          />
          {searching && <span className="text-xs text-muted">Searching…</span>}
        </div>
        <div id={listId} role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-1.5">
          {GROUPS.map((group) => {
            const inGroup = items.filter((item) => item.group === group);
            if (!inGroup.length) return null;
            const name = group === "Tasks" && !q ? "Recently changed tasks" : group;
            return (
              <div key={group} role="group" aria-label={name}>
                <div aria-hidden="true" className="eyebrow px-2.5 pt-2 pb-1">
                  {name}
                </div>
                {inGroup.map((item) => {
                  const i = items.indexOf(item);
                  return (
                    <div
                      key={item.key}
                      id={`${listId}-${item.key}`}
                      role="option"
                      aria-selected={i === current}
                      tabIndex={-1}
                      onMouseMove={() => i !== current && setActive(item.key)}
                      onClick={() => open(item)}
                      onKeyDown={(e) => e.key === "Enter" && open(item)}
                      className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm aria-selected:bg-primary-soft"
                    >
                      {item.icon}
                      <span className={`min-w-0 flex-1 truncate ${item.done ? "text-muted line-through" : ""}`}>
                        {item.label}
                      </span>
                      {item.hint && <span className="shrink-0 truncate text-xs text-muted">{item.hint}</span>}
                    </div>
                  );
                })}
              </div>
            );
          })}
          {items.length === 0 && !searching && (
            <p className="px-2.5 py-6 text-center text-[13px] text-muted">Nothing matches "{typed}".</p>
          )}
        </div>
        <div className="flex gap-3 border-t border-line px-3 py-2 text-xs text-muted">
          <span>↑↓ to move</span>
          <span>Enter to open</span>
          <span>Esc to close</span>
        </div>
      </div>
      {/* A click beside the box closes it too; the keyboard has Escape. After the box: the dialog focuses its first
          control when it opens, which must be the search box. */}
      <button
        type="button"
        aria-hidden="true"
        tabIndex={-1}
        className="fixed inset-0 -z-10 cursor-default"
        onClick={() => ref.current?.close()}
      />
    </dialog>
  );
}
