import { PanelHead } from "../../../shared/ui/PanelHead";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { blockingError } from "../../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../../shared/ui/Feedback";
import { useTeam } from "../api";
import type { ProjectChoice, Team } from "../types";
import { AddLead } from "./AddLead";
import { TeamLimitsForm } from "./TeamLimitsForm";
import { TeammateList } from "./TeammateList";

/**
 * In a project's settings, the one place for the team of its agents: its PM, the teammates the PM made, what an admin
 * allows it, and, from the page, the button that starts them (`start`) and the proposals that wait (`proposals`). Who is
 * not an admin only reads it.
 */
export function TeamSection({
  project,
  admin,
  start,
  proposals,
}: {
  project: ProjectChoice;
  admin: boolean;
  start: ReactNode;
  proposals: ReactNode;
}) {
  const { data: team, error, isLoading } = useTeam(project.id);
  return (
    <section aria-labelledby="project-team" className="mt-6">
      {isLoading ? (
        <SkeletonList count={2} />
      ) : blockingError(error, team) || !team ? (
        <QueryError error={error} what="The team" compact />
      ) : (
        <div className="card">
          <PanelHead id="project-team" icon="users" title="Team" />
          <div className="divide-y divide-line">
            <Lead team={team} project={project} admin={admin} start={start} />
            {(team.lead || team.teammates.length > 0) && (
              <TeammateList team={team} project={project.id} admin={admin} />
            )}
            {proposals}
            {team.lead && admin && <TeamLimitsForm team={team} project={project.id} />}
          </div>
        </div>
      )}
    </section>
  );
}

function Lead({
  team: { lead },
  project,
  admin,
  start,
}: {
  team: Team;
  project: ProjectChoice;
  admin: boolean;
  start: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-5">
      <div className="min-w-0 flex-1 basis-60">
        {lead ? (
          <p className="text-[13px] break-words text-fg-2">
            <span className="font-medium text-fg">{lead.name}</span> is the project manager. It plans, makes its
            teammates and gives them tasks.
          </p>
        ) : (
          <p className="text-[13px] text-fg-2">
            No agent leads this project yet. Its project manager plans, makes its own teammates and gives them tasks.
            {!admin && " An admin adds it here."}
          </p>
        )}
        {lead?.disabled && (
          <p className="mt-1 text-[13px] text-warning">
            It is disabled, so nothing starts.{" "}
            {admin && (
              <Link to="/settings/agents" className="font-medium underline">
                Enable it in Settings → Agents
              </Link>
            )}
          </p>
        )}
      </div>
      {lead ? !lead.disabled && start : admin && <AddLead project={project} />}
    </div>
  );
}
