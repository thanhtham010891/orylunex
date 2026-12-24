import { useEffect, useState } from "react";
import { fromDayNumber, dayNumber } from "../../shared/lib/dates";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { useActionToast } from "../../shared/ui/Toast";
import { useSetResumeDate } from "./api";
import type { Task } from "./types";

/** The day a pending task returns by itself to the status it left:
 * a day after the org's today, or none (it waits). Saved when the field loses focus. */
export function ResumeDate({ task }: { task: Pick<Task, "id" | "version" | "resume_on"> }) {
  const { toast, run } = useActionToast();
  const save = useSetResumeDate();
  const [value, setValue] = useState(task.resume_on ?? "");
  useEffect(() => {
    setValue(task.resume_on ?? "");
  }, [task.resume_on]);
  const tomorrow = fromDayNumber(dayNumber(orgTodayIso()) + 1);

  async function commit(next: string) {
    if (next === (task.resume_on ?? "")) return;
    if (next && next < tomorrow) {
      toast("The resume date must be after today.", { type: "error" });
      setValue(task.resume_on ?? "");
      return;
    }
    const saved = await run(
      () => save.mutateAsync({ id: task.id, version: task.version, resume_on: next || null }),
      next ? "Resume date set" : "Resume date cleared",
    );
    if (!saved) setValue(task.resume_on ?? "");
  }

  return (
    <span className="flex flex-wrap items-center gap-1.5">
      <input
        type="date"
        aria-label="Resume on"
        title="On this day the task returns to the status it had before"
        className="input h-7 w-36 text-[13px]"
        min={tomorrow}
        value={value}
        disabled={save.isPending}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => void commit(value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") void commit(value);
        }}
      />
      {task.resume_on && (
        <button
          type="button"
          className="btn btn-ghost h-7 px-2 text-[13px]"
          disabled={save.isPending}
          onClick={() => void commit("")}
        >
          Clear
        </button>
      )}
    </span>
  );
}
