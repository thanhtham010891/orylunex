import { useState } from "react";
import { useIsAdmin } from "../../features/account";
import { AgentList } from "../../features/agents";
import { useProjects } from "../../features/projects";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { AdminOnly } from "../AdminOnly";
import { SettingsTabs } from "../SettingsTabs";

/** Settings → Agents: the AI agents that work on the tasks, their roles and their tokens. */
export function AgentsPage() {
  useDocumentTitle("Agents");
  const { data: projects, isLoading, error } = useProjects();
  const [adding, setAdding] = useState(false);
  const admin = useIsAdmin();
  return (
    <>
      <PageHeader
        title="Settings"
        subtitle="For everyone in your organization."
        actions={
          admin && (
            <button type="button" className="btn btn-primary" disabled={adding} onClick={() => setAdding(true)}>
              <Icon name="plus" className="size-4" />
              Add agent
            </button>
          )
        }
      />
      <SettingsTabs />
      {/* The roles name the projects: without them, a role in a project could not be shown or changed. */}
      <AdminOnly>
        {isLoading ? (
          <SkeletonList count={2} />
        ) : blockingError(error, projects) || !projects ? (
          <QueryError error={error} what="The projects" />
        ) : (
          <AgentList
            projects={projects.map((p) => ({ id: p.id, name: p.name, code: p.code }))}
            adding={adding}
            onAddingDone={() => setAdding(false)}
          />
        )}
      </AdminOnly>
    </>
  );
}
