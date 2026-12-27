import { LIMITS } from "../../shared/api/limits";
import { Field } from "../../shared/ui/FormFields";
import type { MachineFields } from "./startDefaults";

/** The fields of the owner's machine. */
export function StartMachine({
  machine,
  onChange,
}: {
  machine: MachineFields;
  onChange: (patch: Partial<MachineFields>) => void;
}) {
  const text = (key: keyof MachineFields, label: string, max: number, hint: string) => (
    <Field id={`start-${key}`} label={label} hint={hint}>
      <input
        id={`start-${key}`}
        className="input font-mono text-xs"
        maxLength={max}
        value={machine[key]}
        onChange={(e) => onChange({ [key]: e.target.value })}
      />
    </Field>
  );
  return (
    <div className="mb-4 grid gap-3 sm:grid-cols-2">
      {text("repository", "Repository folder", LIMITS.repository, "Absolute: /Users/me/shop")}
      {text("base_branch", "Base branch", LIMITS.baseBranch, "Where milestones start; only you merge into it")}
      {text("check_command", "Check command", LIMITS.checkCommand, "One command, without a shell: npm test")}
      {text("mcp_url", "MCP address", LIMITS.mcpUrl, "Of orylunex mcp --transport http: http://127.0.0.1:8765")}
      {text("setup", "Setup command", LIMITS.checkCommand, "In each new worktree: pnpm install --ignore-scripts")}
      {text("claude_config_dir", "Claude config folder", LIMITS.configDir, "Only if Claude Code is not in ~/.claude")}
    </div>
  );
}
