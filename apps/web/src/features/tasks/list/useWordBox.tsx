import {
  type ChangeEvent,
  type KeyboardEvent,
  type SyntheticEvent,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { code } from "../../../shared/ui/loadable";
import { useActors, useTags } from "../api";
import { parseSearch, tokenAt } from "./searchQuery";
import type { Suggestion } from "./words";

export const wordsCode = code(() => import("./words"));

/**
 * A text box whose words can be filters or fields ("#bug !high @dev-bot"). While one is typed, what can complete it is
 * offered (a combobox): the arrows choose, Enter or a click writes it, Escape closes the suggestions. Their code loads
 * with the first focus. `kind`: words of a search, or of a new task.
 */
export function useWordBox(initial: string, kind: "search" | "new") {
  const [text, setText] = useState(initial);
  const [caret, setCaret] = useState(initial.length);
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  // The word whose suggestions Escape closed: they stay closed until another word is typed.
  const [closedFor, setClosedFor] = useState<string | null>(null);
  const [words, setWords] = useState(wordsCode.loaded);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const inUse = useTags(focused).data ?? [];
  const actors = useActors().data;

  const { token, start } = tokenAt(text, caret);
  const offered: Suggestion[] =
    words && focused && token !== closedFor
      ? words[kind === "new" ? "suggestionsForNew" : "suggestionsFor"](
          token,
          inUse,
          parseSearch(text.slice(0, start) + text.slice(caret)).tags,
          (actors ?? []).filter((a) => kind === "search" || !a.disabled).map((a) => a.name),
        )
      : [];

  function edit(value: string, at = value.length) {
    setText(value);
    setCaret(at);
    setActive(0);
    setClosedFor(null);
  }

  function complete(s: Suggestion) {
    const before = text.slice(0, start) + s.value + " ";
    const after = text.slice(caret).trimStart();
    edit(before + after, before.length);
    placeCaret.current = before.length;
  }

  // After a suggestion is written, the caret goes after it before the next key can be typed: React has set the new
  // text, which put the caret at its end.
  const placeCaret = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (placeCaret.current === null) return;
    input.current?.setSelectionRange(placeCaret.current, placeCaret.current);
    placeCaret.current = null;
  });

  /** Handles the keys of the suggestions; false for a key left to the box. */
  function onKey(e: KeyboardEvent): boolean {
    // The Enter that ends a composition (Vietnamese, Chinese) is not one for the box; Safari only says so by 229.
    if (e.nativeEvent.isComposing || e.keyCode === 229) return true;
    const chosen = offered[active];
    if (!chosen) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp")
      setActive((active + (e.key === "ArrowDown" ? 1 : offered.length - 1)) % offered.length);
    else if (e.key === "Enter") complete(chosen);
    else if (e.key === "Escape") setClosedFor(token);
    else return false;
    e.preventDefault();
    return true;
  }

  return {
    text,
    edit,
    onKey,
    input,
    actors,
    /** For the `<input>`. */
    props: {
      ref: input,
      type: "text",
      role: "combobox",
      "aria-autocomplete": "list",
      "aria-expanded": offered.length > 0,
      "aria-controls": listId,
      "aria-activedescendant": offered[active] ? `${listId}-${active}` : undefined,
      autoComplete: "off",
      value: text,
      onChange: (e: ChangeEvent<HTMLInputElement>) =>
        edit(e.target.value, e.target.selectionStart ?? e.target.value.length),
      // Not while a suggestion's caret waits to be placed: React reports the old one after the key that wrote it.
      onSelect: (e: SyntheticEvent<HTMLInputElement>) =>
        placeCaret.current === null && setCaret(e.currentTarget.selectionStart ?? text.length),
      onFocus: () => {
        setFocused(true);
        void wordsCode.load().then(setWords, () => undefined);
      },
      onBlur: () => setFocused(false),
    } as const,
    /** For after the `<input>`, in the same positioned box. */
    list: words && (
      <words.SuggestionList id={listId} offered={offered} active={active} onActive={setActive} onChoose={complete} />
    ),
  };
}
