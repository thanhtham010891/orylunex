/** What can be written in the search box. */
const SYNTAX: [string, string][] = [
  ["#bug", "tagged bug (several: all of them)"],
  ["#12", "opens task 12"],
  ["!high, !medium, !low", "of this priority"],
  ["is:task, is:run, is:milestone", "of this type (several: any)"],
  ["is:overdue", "past its due date"],
  ["@dev-bot, @none", "assigned to them, or to nobody"],
  ["other words", "in the title or description"],
  ["Enter", "applies the search; Escape undoes the typing"],
];

/** Shown under the search box by its "?". */
export function SearchHelp() {
  return (
    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
      {SYNTAX.map(([syntax, meaning]) => (
        <div key={syntax} className="contents">
          <dt className="font-medium text-fg-2">{syntax}</dt>
          <dd className="text-muted">{meaning}</dd>
        </div>
      ))}
    </dl>
  );
}
