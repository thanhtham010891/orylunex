import { useEffect, useId, useRef } from "react";
import { formatDateTime } from "../../shared/lib/format";
import { CopyButton } from "../../shared/ui/CopyButton";
import type { NewLink } from "./types";

const LOOPBACK = ["localhost", "127.0.0.1", "[::1]"];

/** A new link, shown this once: only a hash of its secret is kept. Open while `link` is set. */
export function LinkDialog({ link, onClose }: { link: NewLink | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (link && !dialog.open) dialog.showModal();
    if (!link && dialog.open) dialog.close();
  }, [link]);
  const address = link ? window.location.origin + link.url_path : "";
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto w-[min(520px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      {link && (
        <>
          <h2 id={titleId} className="mb-1.5 text-base font-semibold">
            {link.person ? `New password for ${link.person.name}` : "Invite link"}
          </h2>
          <p className="mb-4 text-fg-2">
            Copy it now: it is shown this once. It works once, until {formatDateTime(link.expires_at)}. Whoever opens it{" "}
            {link.person ? `sets the password of ${link.person.name}` : "joins as a member"}: send it to that person
            only.
          </p>
          {LOOPBACK.includes(window.location.hostname) && (
            <p className="mb-4 text-fg-2">
              This address works on this machine only. For another one, open Orylunex at the address others reach it at,
              and make the link there.
            </p>
          )}
          <div className="mb-5 flex flex-wrap gap-2">
            <input
              ref={input}
              readOnly
              aria-label="Link"
              className="input min-w-0 flex-1 font-mono text-xs"
              value={address}
              onFocus={(e) => e.currentTarget.select()}
            />
            <CopyButton text={address} className="btn" onRefused={() => input.current?.select()} />
          </div>
          <div className="flex justify-end">
            <button type="button" className="btn btn-primary" onClick={onClose}>
              Done
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
