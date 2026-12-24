import { type KeyboardEvent, Suspense, useId, useState } from "react";
import { useNavigate } from "react-router";
import { LIMITS } from "../../../shared/api/limits";
import { taskNumber } from "../../../shared/lib/mentions";
import { Icon } from "../../../shared/ui/Icon";
import { code, loadable } from "../../../shared/ui/loadable";
import { parseSearch } from "./searchQuery";
import { useWordBox } from "./useWordBox";

// Shown when asked for: not part of the first visit.
const SearchHelp = loadable(
  code(() => import("./SearchHelp")),
  (m) => m.SearchHelp,
);

/**
 * The search box of a task list, which also holds its filters as words ("#bug !high is:milestone login"). Nothing
 * changes while typing: Enter applies the search (`#12` alone opens task 12), Escape puts back the one applied. While a filter is typed, what can
 * complete it is offered (useWordBox).
 */
export function SearchBox({ applied, onApply }: { applied: string; onApply: (search: string) => void }) {
  const box = useWordBox(applied, "search");
  const { text, edit } = box;
  const [help, setHelp] = useState(false);
  const ids = useId();
  const navigate = useNavigate();

  // A search applied elsewhere (a tag clicked in a row, the overdue count) shows here: state adjusted while rendering,
  // as React advises, rather than in an effect.
  const [shown, setShown] = useState(applied);
  if (shown !== applied) {
    setShown(applied);
    edit(applied);
  }

  const unknown = parseSearch(applied).unknown;
  // The server searches this many characters of words: a longer search is not applied, so the list never fails.
  // Not `tooLong`: the box is on the first screen, which has a size budget, and the number is never long.
  const over = parseSearch(text).text.length - LIMITS.searchText;

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (box.onKey(e)) return;
    if (e.key === "Enter") {
      e.preventDefault();
      const number = taskNumber(text);
      if (number !== null) void navigate(`/tasks/${number}`);
      else if (over <= 0) onApply(text);
    } else if (e.key === "Escape") {
      e.preventDefault();
      edit(applied);
    }
  }

  const helpId = `${ids}-help`;
  return (
    <div className="relative min-w-0 flex-1 md:min-w-[280px]">
      <Icon
        name="search"
        className="pointer-events-none absolute top-[18px] left-3 size-4 -translate-y-1/2 text-muted"
      />
      <input
        {...box.props}
        id="search"
        // Not type="search": its own clear button would come beside this one.
        inputMode="search"
        enterKeyHint="search"
        aria-label="Search tasks"
        aria-keyshortcuts="/"
        aria-invalid={over > 0}
        aria-describedby={over > 0 ? `${ids}-error` : unknown.length ? `${ids}-unknown` : undefined}
        className={`input pl-9 ${text ? "pr-28" : "pr-9"}`}
        placeholder="Search…  #tag  !high  is:milestone"
        spellCheck={false}
        maxLength={300}
        onKeyDown={onKeyDown}
      />
      <div className="absolute top-0 right-1 flex h-9 items-center gap-1">
        {text !== applied && (
          <kbd className="kbd" title="Press Enter to search">
            Enter
          </kbd>
        )}
        {text && (
          <button
            type="button"
            aria-label="Clear the search"
            className="btn btn-ghost btn-icon size-7"
            onClick={() => {
              edit("");
              onApply("");
              box.input.current?.focus();
            }}
          >
            <Icon name="x" className="size-3.5" />
          </button>
        )}
        <button
          type="button"
          aria-label="How to search"
          aria-expanded={help}
          aria-controls={helpId}
          className="btn btn-ghost btn-icon size-7 text-xs font-semibold"
          onClick={() => setHelp(!help)}
        >
          ?
        </button>
      </div>
      {box.list}
      {over > 0 && (
        <p
          id={`${ids}-error`}
          className="field-error mt-1"
        >{`At most ${LIMITS.searchText} characters: remove ${over}.`}</p>
      )}
      {unknown.length > 0 && (
        <p id={`${ids}-unknown`} className="mt-1 text-xs text-warning">
          Not a filter (see ?), searched as text: {unknown.join(", ")}
        </p>
      )}
      <div id={helpId} hidden={!help}>
        {help && (
          <Suspense fallback={null}>
            <SearchHelp />
          </Suspense>
        )}
      </div>
    </div>
  );
}
