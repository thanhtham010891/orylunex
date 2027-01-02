import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { matching, written, zonesWith } from "../lib/zoneNames";

interface Props {
  id: string;
  /** Empty: none is chosen yet. */
  value: string;
  onChange: (zone: string) => void;
  className?: string;
}

/** Chooses a time zone by typing a part of its name: there are over 400, too many for a menu. */
export function TimeZoneField({ id, value, onChange, className = "" }: Props) {
  const listId = useId();
  const list = useRef<HTMLUListElement>(null);
  const [typed, setTyped] = useState<string | null>(null); // null: closed
  const [active, setActive] = useState("");
  const open = typed !== null;
  const found = open ? matching(zonesWith(value), typed) : [];
  const at = Math.max(0, found.indexOf(active));
  useEffect(() => {
    if (open) list.current?.children[at]?.scrollIntoView?.({ block: "nearest" });
  }, [open, at]);

  const type = (text: string) => {
    setTyped(text);
    setActive(text ? "" : value); // nothing typed: Enter keeps the zone
  };
  const choose = (zone: string | undefined) => {
    if (zone && zone !== value) onChange(zone);
    setTyped(null);
  };
  /** A name typed in full counts, whatever the person goes on to. */
  const leave = () => choose(found.find((zone) => written(zone).toLowerCase() === written(typed ?? "").toLowerCase()));

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step) {
      event.preventDefault();
      if (open) setActive(found[(at + step + found.length) % found.length] ?? "");
      else type("");
    } else if (open && event.key === "Enter") {
      event.preventDefault(); // it would send the form
      if (found.length) choose(found[at]);
    } else if (open && event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setTyped(null);
    }
  }

  return (
    <div className={`relative ${className}`}>
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && found.length ? `${listId}-${at}` : undefined}
        autoComplete="off"
        spellCheck={false}
        className="input choice w-full"
        placeholder={open ? "Type to search" : "Choose a time zone"}
        value={typed ?? written(value)}
        onClick={() => (typed === "" ? setTyped(null) : !open && type(""))}
        onChange={(e) => type(e.target.value)}
        onKeyDown={onKeyDown}
        onBlur={leave}
      />
      <p role="status" className="sr-only">
        {open && !found.length && "No time zone has this name"}
      </p>
      {open && (
        <div className="absolute inset-x-0 top-full z-20 mt-1 rounded-lg border border-line bg-surface text-sm shadow-lg">
          <ul
            ref={list}
            id={listId}
            role="listbox"
            aria-label="Zones"
            hidden={!found.length}
            onMouseDown={(e) => e.preventDefault()} // the field keeps the focus
            className="max-h-60 overflow-y-auto p-1"
          >
            {found.map((zone, i) => (
              <li
                key={zone}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={zone === value}
                className={`cursor-pointer rounded-md px-2.5 py-1.5 ${i === at ? "bg-primary-soft" : "hover:bg-surface-2"} ${zone === value ? "font-semibold" : ""}`}
                onMouseDown={() => choose(zone)}
              >
                {written(zone)}
              </li>
            ))}
          </ul>
          {!found.length && (
            <p aria-hidden className="px-3.5 py-2.5 text-muted">
              No time zone has this name
            </p>
          )}
        </div>
      )}
    </div>
  );
}
