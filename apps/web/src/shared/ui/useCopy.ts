import { useToast } from "./Toast";

/** Copies a text; a toast says that it did, naming `what`, or that the browser refused. */
export function useCopy(): (text: string, what: string) => void {
  const toast = useToast();
  return (text, what) => {
    const refused = () => toast(`Could not copy the ${what}: the browser refused.`, { type: "error" });
    // Browsers offer the clipboard on https and on this computer only, not over plain http on a network.
    if (!navigator.clipboard) refused();
    else navigator.clipboard.writeText(text).then(() => toast(`Copied the ${what}`), refused);
  };
}
