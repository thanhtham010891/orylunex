import { JoinForm } from "../../features/account";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";

/** What an invite or a reset link opens: the one page that needs no session. */
export function JoinPage() {
  useDocumentTitle("Join");
  return <JoinForm />;
}
