import { useState } from "react";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { useActionToast } from "../../shared/ui/Toast";
import { usePeople, usePeopleMutations } from "./api";
import { usePerson } from "./session";
import { LinkDialog } from "./LinkDialog";
import { OpenLinks } from "./OpenLinks";
import { PersonRow } from "./PersonRow";
import type { NewLink } from "./types";

/** Settings → People: everyone who can sign in, the invite button, and the links that are still open. */
export function PeopleList() {
  const people = usePeople();
  const me = usePerson();
  const { makeLink } = usePeopleMutations();
  const { fail } = useActionToast();
  const [made, setMade] = useState<NewLink | null>(null);
  if (people.isLoading) return <SkeletonList count={2} />;
  if (blockingError(people.error, people.data)) return <QueryError error={people.error} what="The people" />;
  return (
    <>
      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="text-[13px] text-fg-2">
          An invite link lets one person join as a member. Only an admin manages people and agents, changes these
          settings, deletes projects and empties the trash.
        </p>
        <button
          type="button"
          className="btn btn-primary shrink-0"
          disabled={makeLink.isPending}
          onClick={() => makeLink.mutate({ kind: "invite" }, { onSuccess: setMade, onError: fail })}
        >
          Invite
        </button>
      </div>
      <ul aria-label="People" className="mb-6 flex flex-col gap-3">
        {(people.data ?? []).map((p) => (
          <PersonRow
            key={p.id}
            person={p}
            you={p.id === me?.id}
            making={makeLink.isPending}
            onReset={() => makeLink.mutate({ kind: "reset", person_id: p.id }, { onSuccess: setMade, onError: fail })}
          />
        ))}
      </ul>
      <OpenLinks />
      <LinkDialog link={made} onClose={() => setMade(null)} />
    </>
  );
}
