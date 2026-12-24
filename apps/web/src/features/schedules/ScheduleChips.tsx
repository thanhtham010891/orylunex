import { Icon } from "../../shared/ui/Icon";
import { STATE_LABEL } from "./describe";
import type { ScheduleState } from "./types";

const STATE_TONE: Record<ScheduleState, string> = {
  active: "border-success/30 bg-success-soft text-success",
  paused: "border-warning/30 bg-warning-soft text-warning",
  ended: "text-muted",
};

export function StateChip({ state }: { state: ScheduleState }) {
  return (
    <span className={`chip ${STATE_TONE[state]}`}>
      <Icon name={state === "active" ? "repeat" : state === "paused" ? "pause" : "checkCircle"} className="size-3" />
      {STATE_LABEL[state]}
    </span>
  );
}
