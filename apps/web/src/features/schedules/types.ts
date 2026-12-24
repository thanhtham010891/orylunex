import type { components } from "../../shared/api/schema";
import type { ProjectRef } from "../projects";
import type { Priority } from "../tasks";

export type Frequency = "daily" | "weekly" | "monthly" | "yearly";
export type ScheduleState = "active" | "paused" | "ended";

export type Trigger = "fixed" | "after_completion";

/** Fields of every rule. */
interface RuleBase {
  /** fixed: each run is created when its time comes; after_completion: when the current run is closed. */
  trigger: Trigger;
  /** after_completion only: the next run is counted from the run's due date, or from the day it was closed. */
  basis?: "due" | "completion";
  /** fixed only: IANA time zone in which dates and times are read. */
  timezone?: string;
  /** fixed only: skip = an open run becomes missed when the next one is due; stack = it stays open. */
  missed?: "skip" | "stack";
  starts_on: string;
  until: string | null;
  max_runs: number | null;
  /** start_date of a run = due − span_days (0: no start date). */
  span_days: number;
}

/** Every N days / weeks / months / years. */
export interface PatternRule extends RuleBase {
  kind: "rule";
  frequency: Frequency;
  interval: number;
  /** 0 = Monday … 6 = Sunday; weekly only. */
  weekdays: number[];
  /** fixed only: local time of day "HH:MM", or null for a date-only run. */
  time?: string | null;
}

/** A cron expression (fixed trigger only): minute hour day-of-month month day-of-week, in local time. */
export interface CronRule extends RuleBase {
  trigger: "fixed";
  kind: "cron";
  expr: string;
}

export type Rule = PatternRule | CronRule;
export type RuleKind = Rule["kind"];

/** The schedule types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

/** `open_runs`: only on a single schedule, its open runs as tasks. `streak`: done runs in a row. */
export type Schedule = Schemas["ScheduleOut"];

/** The rule the API returns must be one the form can edit: this line fails the build when they drift apart. */
type Expect<T extends true> = T;
export type RuleFromApiIsEditable = Expect<Schedule["rule"] extends Rule ? true : false>;

export interface ScheduleInput {
  title: string;
  description: string;
  tags: string[];
  priority: Priority;
  project_id: number | null;
  rule: Rule;
}

/** One upcoming run of a rule, computed by the server: `at` (UTC) and `local` for fixed rules only. */
export type RunPreview = Schemas["RunPreviewOut"];
/** A run as listed on its schedule's page. */
export type RunRef = Schemas["RunRefOut"];

export type ScheduleEvent = { id: number; schedule_id: number; created_at: string; via: "assistant" | null } & (
  | { type: "created"; changes: { title: string } }
  | {
      type: "updated";
      changes: {
        template?: true;
        priority?: { from: Priority; to: Priority };
        project?: { from: ProjectRef | null; to: ProjectRef | null };
        rule?: { from: Rule; to: Rule };
      };
    }
  | { type: "paused" | "resumed" | "restored"; changes: Record<string, never> }
  | { type: "ended"; changes: { reason: "until" | "max_runs" } }
  | { type: "trashed"; changes: { reason?: "project_deleted"; project?: ProjectRef } }
);
