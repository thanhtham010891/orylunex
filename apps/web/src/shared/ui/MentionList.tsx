/** A task offered while a mention is typed. */
export interface MentionOption {
  id: number;
  title: string;
  /** Shown after the title, e.g. its project. */
  detail?: string;
}

/** The tasks a mention being typed offers, under the text. `at` is the chosen one. */
export function MentionList({
  id,
  offered,
  at,
  onPoint,
  onChoose,
}: {
  id: string;
  offered: MentionOption[];
  at: number;
  onPoint: (index: number) => void;
  onChoose: (option: MentionOption) => void;
}) {
  return (
    <ul
      id={id}
      role="listbox"
      aria-label="Tasks to mention"
      hidden={!offered.length}
      className="absolute inset-x-0 top-full z-20 mt-1 overflow-hidden rounded-lg border border-line bg-surface py-1 shadow-lg"
    >
      {offered.map((o, i) => (
        <li
          key={o.id}
          id={`${id}-${i}`}
          role="option"
          aria-selected={i === at}
          tabIndex={-1}
          className="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-[13px] aria-selected:bg-primary-soft"
          // Keeps the focus in the text, so the mention goes where the caret is.
          onMouseDown={(e) => e.preventDefault()}
          onMouseEnter={() => onPoint(i)}
          onClick={() => onChoose(o)}
          onKeyDown={(e) => e.key === "Enter" && onChoose(o)}
        >
          <span className="min-w-8 shrink-0 font-mono text-xs text-muted tabular-nums">#{o.id}</span>
          <span className="min-w-0 flex-1 truncate">{o.title}</span>
          {o.detail && <span className="shrink-0 text-xs text-muted">{o.detail}</span>}
        </li>
      ))}
    </ul>
  );
}
