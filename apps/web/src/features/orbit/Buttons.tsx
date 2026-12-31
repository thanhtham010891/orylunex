import { useEffect, useState } from "react";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { MENU_ITEM, MoreMenu } from "../../shared/ui/MoreMenu";
import type { Orbit, OrbitCommand } from "./types";

/** For how long a new button takes no click: the second click of a double click was meant for the one before it. */
const SETTLES_MS = 600;

type Main = { text: string; does: OrbitCommand | "ask"; look?: string; locked?: boolean };

/** The one button of each state. */
function mainOf({ doing, missing }: Orbit): Main {
  switch (doing) {
    case "off":
      return { text: "Start", does: "start", look: "btn-primary", locked: missing !== "" };
    case "starting":
      return { text: "Cancel", does: "stop" };
    case "stopping":
      return { text: "Force stop", does: "ask", look: "btn-danger" };
    case "forcing":
      return { text: "Force stop", does: "ask", look: "btn-danger", locked: true };
    case "running":
    case "waiting":
    case "restarting":
      return { text: "Stop", does: "stop" };
  }
}

interface Props {
  orbit: Orbit;
  busy: boolean;
  press: (command: OrbitCommand) => void;
}

/** What an admin can do in each state. */
export function Buttons({ orbit, busy, press }: Props) {
  const { doing, sessions } = orbit;
  const main = mainOf(orbit);
  const [settled, setSettled] = useState(main.text);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(main.text), SETTLES_MS);
    return () => clearTimeout(timer);
  }, [main.text]);
  const runs = doing === "running" || doing === "waiting";
  const [asked, setAsked] = useState(false);
  // It ended while the question was open: that is not to open by itself the next time it runs.
  if (asked && !runs && doing !== "stopping") setAsked(false);
  const held = busy || settled !== main.text;
  return (
    <>
      <button
        // The same element in each state, never `disabled` for a moment: the focus stays on it.
        type="button"
        className={`btn ${main.look ?? ""}`}
        disabled={main.locked}
        aria-disabled={held}
        onClick={() => {
          if (held) return;
          if (main.does === "ask") setAsked(true);
          else press(main.does);
        }}
      >
        {main.text}
      </button>
      {runs && (
        <MoreMenu label="More ways to stop">
          <button type="button" className={`${MENU_ITEM} text-danger`} disabled={busy} onClick={() => setAsked(true)}>
            Force stop…
          </button>
        </MoreMenu>
      )}
      <ConfirmDialog
        open={asked}
        title="Force stop orbit?"
        message={`${sessions.length ? `${plural(sessions.length, "Claude Code session")} at work ${sessions.length === 1 ? "is" : "are"} ended at once.` : "Everything it started is ended at once."} Files that were changed stay, and the team goes on from there after the next start.`}
        confirmText="Force stop"
        busy={busy}
        onConfirm={() => {
          setAsked(false);
          press("force-stop");
        }}
        onCancel={() => setAsked(false)}
      />
    </>
  );
}
