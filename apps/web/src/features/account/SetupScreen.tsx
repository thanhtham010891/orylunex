import { useCopy } from "../../shared/ui/useCopy";
import { Logo } from "../../shared/ui/Logo";

const COMMAND = "orylunex account setup";

/** Before the admin is set up: the command that does it. The page goes on by itself once it has run. */
export function SetupScreen() {
  const copy = useCopy();
  return (
    <main className="mx-auto max-w-md px-5 py-16">
      <Logo />
      <h1 className="mt-6 text-base font-semibold">Set up the admin</h1>
      <p className="mt-1.5 text-[13px] text-fg-2">
        Orylunex has no admin yet. On the machine where it runs, in another terminal, run this, with the same --db or
        ORYLUNEX_DB as orylunex serve if you gave it one:
      </p>
      <div className="mt-3 flex items-center gap-2">
        <pre
          aria-label="Command"
          className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-surface-2 p-3 font-mono text-xs"
        >
          {COMMAND}
        </pre>
        <button type="button" className="btn shrink-0" onClick={() => copy(COMMAND, "command")}>
          Copy
        </button>
      </div>
    </main>
  );
}
