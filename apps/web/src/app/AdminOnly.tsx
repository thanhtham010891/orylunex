import type { ReactNode } from "react";
import { usePerson } from "../features/account";
import { EmptyState } from "../shared/ui/Feedback";

/** What an admin's page shows a member who follows a link to it: the server refuses what is on it. */
export function AdminOnly({ children }: { children: ReactNode }) {
  const person = usePerson();
  if (person?.access === "member")
    return (
      <EmptyState icon="users" title="Only an admin can do this." message="Ask an admin of this Orylunex to do it." />
    );
  return children;
}
