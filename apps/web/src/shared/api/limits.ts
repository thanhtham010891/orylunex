/** Limits enforced by the API, mirrored to validate forms before sending. */
export const LIMITS = {
  title: 100,
  description: 50_000,
  tags: 10,
  tagLength: 30,
  projectName: 50,
  /** A project's code: 2 to 10 of A-Z, 0-9 and '-', starting with a letter (projects/models.py). */
  projectCode: 10,
  actorName: 40,
  /** A password (accounts/models.py). */
  passwordMin: 12,
  password: 128,
  /** An agent's specialty in one of its projects (actors/models.py). */
  specialty: 20,
  projectDescription: 50_000,
  blockersPerTask: 20,
  attachmentsPerTask: 20,
  attachmentSize: 10 * 1024 * 1024,
  ruleInterval: 365,
  ruleMaxRuns: 1000,
  ruleSpanDays: 365,
  ruleCron: 100,
  trashRetentionMin: 7,
  trashRetentionMax: 90,
  projectStatuses: 12,
  statusName: 30,
  holidays: 100,
  holidayName: 50,
  schedules: 200,
  bulkTasks: 200,
  /** The words of a task search, its filters left out (`q`). */
  searchText: 100,
  comment: 10_000,
  answer: 10_000,
  /** Why a proposal is sent back (proposals/models.py). */
  sendBackReason: 2_000,
  /** The teammates a PM may have at once (actors/models.py). */
  teammates: 20,
  /** Start orbit (launch/models.py): the machine's fields and how many agents. */
  repository: 500,
  baseBranch: 100,
  checkCommand: 190,
  mcpUrl: 300,
} as const;

/**
 * What to remove from a text over its limit, or "" when it fits. Long texts are checked with this instead of
 * `maxLength`: a browser cuts pasted text at `maxLength` without a word.
 */
export function tooLong(text: string, max: number): string {
  const over = text.length - max;
  return over > 0 ? `At most ${max.toLocaleString("en-US")} characters: remove ${over.toLocaleString("en-US")}.` : "";
}
