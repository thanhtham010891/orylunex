import { type KeyboardEvent, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { describeError } from "../../../shared/api/errors";
import { useToast } from "../../../shared/ui/Toast";
import { useAddTask } from "../api";
import type { TaskQuery } from "../types";
import { useWordBox, wordsCode } from "./useWordBox";

/**
 * Adds a task to the list or the board it starts, without leaving it: Enter creates it and empties the line for the
 * next one, Escape empties it. Some words set a field ("#bug !high @dev-bot"): see `parseNewTask`.
 */
export function AddTaskLine({
  query,
  me,
  hidden,
}: {
  /** The project (or Home) of the list, and its filters: they may hide the new task. */
  query: TaskQuery;
  me: number | undefined;
  /** Not shown for now; what is written stays. */
  hidden: boolean;
}) {
  const box = useWordBox("", "new");
  const [error, setError] = useState("");
  const { mutateAsync: create } = useAddTask();
  const toast = useToast();
  const navigate = useNavigate();
  const saving = useRef(false);
  const errorId = useId();
  // The line may go on being written while the task is saved.
  const latest = useRef("");
  latest.current = box.text;

  async function add(sent: string) {
    if (saving.current || !sent.trim()) return;
    saving.current = true;
    try {
      const { addWritten } = await wordsCode.load();
      const refused = await addWritten(sent, {
        query,
        me,
        actors: box.actors,
        create,
        latest,
        saving,
        edit: box.edit,
        toast,
        navigate,
      });
      if (!refused) return;
      setError(refused);
    } catch (err) {
      setError(describeError(err));
    }
    saving.current = false;
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (box.onKey(e)) return;
    if (e.key === "Enter") void add(box.text);
    else if (e.key === "Escape") box.edit("");
    else return;
    e.preventDefault();
    setError("");
  }

  return (
    <div hidden={hidden} className="relative mb-2">
      <input
        {...box.props}
        aria-label="Add a task"
        placeholder="Add a task…"
        enterKeyHint="done"
        className="input"
        aria-invalid={!!error}
        aria-describedby={error ? errorId : undefined}
        onKeyDown={onKeyDown}
      />
      {box.list}
      {error && (
        <p id={errorId} role="alert" className="field-error mt-1">
          {error}
        </p>
      )}
    </div>
  );
}
