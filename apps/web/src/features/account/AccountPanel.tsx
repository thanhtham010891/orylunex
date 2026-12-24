import { Section } from "../../shared/ui/Feedback";
import { useActionToast } from "../../shared/ui/Toast";
import { useSignOut } from "./api";
import { useSession } from "./session";
import { ChangePassword } from "./ChangePassword";
import { ACCESS_LABEL } from "./types";

/** Settings → Account: who is signed in, their password, and signing out. */
export function AccountPanel() {
  const { data } = useSession();
  const signOut = useSignOut();
  const { fail } = useActionToast();
  if (!data) return null;
  const { person } = data;
  return (
    <div className="flex flex-col gap-6">
      <Section
        id="account"
        icon="users"
        title={person.name}
        bodyClassName="px-4 py-4"
        actions={
          <button
            type="button"
            className="btn btn-sm"
            disabled={signOut.isPending}
            // A new page: nothing read as this person stays in the browser's memory.
            onClick={() => signOut.mutate(undefined, { onSuccess: () => window.location.assign("/"), onError: fail })}
          >
            Sign out
          </button>
        }
      >
        <p className="text-[13px] text-fg-2">
          {ACCESS_LABEL[person.access]}.{" "}
          {person.access === "admin"
            ? "You manage the people and the agents."
            : "An admin manages the people and the agents."}
        </p>
      </Section>
      <Section id="password" icon="edit" title="Password" bodyClassName="px-4 py-4">
        <ChangePassword person={person} />
      </Section>
    </div>
  );
}
