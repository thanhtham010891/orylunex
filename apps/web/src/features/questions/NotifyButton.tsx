import { useState } from "react";
import { describeError } from "../../shared/api/errors";
import { useToast } from "../../shared/ui/Toast";
import { useCounts } from "./api";
import { isNotifying, startNotifying, stopNotifying } from "./notify";

/** Turns the notifications of this browser on or off. Where they cannot be had, pressing it says why. */
export function NotifyButton() {
  const toast = useToast();
  const { refetch } = useCounts();
  const [on, setOn] = useState(isNotifying);
  const [busy, setBusy] = useState(false);
  async function turnOn() {
    setBusy(true);
    try {
      const refused = await startNotifying(async () => (await refetch({ throwOnError: true })).data ?? []);
      if (refused) {
        toast(refused, { type: "error", group: "notify" });
        return;
      }
      setOn(true);
      toast("While an Orylunex tab is open, this browser tells you when more waits for you.", { group: "notify" });
    } catch (error) {
      toast(describeError(error), { type: "error", group: "notify" });
    } finally {
      setBusy(false);
    }
  }
  function turnOff() {
    stopNotifying();
    setOn(false);
  }
  return (
    <button type="button" className="btn" disabled={busy} onClick={on ? turnOff : () => void turnOn()}>
      {on ? "Turn off notifications" : "Turn on notifications"}
    </button>
  );
}
