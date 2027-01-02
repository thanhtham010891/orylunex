import { useEffect, useId, useRef, useState } from "react";
import { allRows, fits, heightOf, TOP, type Tree } from "./tree";
import { holds } from "./words";

/** Chooses below which page one goes. `moving`: the page that goes there, whose own branch is no place for it. */
export function PlacePicker({
  tree,
  value,
  moving = null,
  onChange,
}: {
  tree: Tree;
  value: number | null;
  moving?: number | null;
  onChange: (parent: number | null) => void;
}) {
  const [typed, setTyped] = useState("");
  const name = useId();
  const tall = moving === null ? 1 : heightOf(tree, moving);
  // Not its own branch: those are no places that are only too deep.
  const own = new Set<number | null>();
  const rows = allRows(tree).filter(({ page }) => {
    if (page.id !== moving && !own.has(page.parent_id)) return true;
    own.add(page.id);
    return false;
  });
  const places = [{ id: null, title: TOP, level: 0 }, ...rows.map(({ page, level }) => ({ ...page, level }))];
  const found = places.filter((p) => holds(p.title, typed));
  const list = useRef<HTMLDivElement>(null);
  // The chosen place in the middle of the list; a frame later, as the dialog around it is not open yet.
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      const box = list.current;
      const chosen = box?.querySelector("input:checked")?.closest("label");
      if (box && chosen) box.scrollTop = chosen.offsetTop - box.clientHeight / 2;
    });
    return () => cancelAnimationFrame(frame);
  }, []);
  return (
    <div className="grid gap-2 rounded-lg border border-line p-2">
      <input
        type="text"
        className="input h-8"
        aria-label="Find a place"
        placeholder="Find a place…"
        value={typed}
        onChange={(event) => setTyped(event.target.value)}
        // Enter would send the form around it.
        onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
      />
      <div ref={list} role="radiogroup" aria-label="Place" className="relative max-h-60 overflow-y-auto">
        {found.map(({ id, title, level }) => {
          const room = fits(tree, moving, id);
          return (
            <label
              key={id}
              style={{ paddingLeft: `${8 + level * 16}px` }}
              className={`flex min-h-8 items-center gap-2 rounded-md pr-2 text-[13px] has-checked:bg-primary-soft ${room ? "cursor-pointer hover:bg-surface-2" : "text-muted"}`}
            >
              <input
                type="radio"
                name={name}
                checked={value === id}
                disabled={!room}
                onChange={() => onChange(id)}
                className="accent-primary"
              />
              <span className="min-w-0 truncate">{title}</span>
              {!room && (
                <small className="ml-auto shrink-0">{tall > 1 ? "no room for its pages" : "level 4 is the last"}</small>
              )}
            </label>
          );
        })}
      </div>
      {!found.length && (
        <p role="status" className="px-2 text-[13px] text-muted">
          No page has “{typed.trim()}”.
        </p>
      )}
    </div>
  );
}
