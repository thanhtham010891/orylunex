/** The first letters of a name, for who did something: a person in the colour of the app, an agent in grey. */
export function Avatar({ name, person = false }: { name: string; person?: boolean }) {
  const letters = name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2);
  return (
    <span
      aria-hidden
      className={`grid size-7 shrink-0 place-items-center rounded-full text-[11px] font-semibold ${person ? "bg-primary text-on-fill" : "bg-surface-3 text-fg-2"}`}
    >
      {letters
        .map((word) => word.charAt(0))
        .join("")
        .toUpperCase()}
    </span>
  );
}
