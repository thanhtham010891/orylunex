import { useEffect, useId, useRef } from "react";
import { CopyButton } from "../../shared/ui/CopyButton";
import type { AgentWithToken } from "./types";

/**
 * An agent's new token, shown this once (only its digest is kept), with the settings of an MCP client that connects
 * as it, ready to copy. Open while `made` is set.
 */
export function TokenDialog({ made, onClose }: { made: AgentWithToken | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (made && !dialog.open) dialog.showModal();
    if (!made && dialog.open) dialog.close();
  }, [made]);

  const settings = made ? JSON.stringify({ mcpServers: { orylunex: made.settings.stdio } }, null, 2) : "";
  // Only when the server knows where `orylunex mcp --transport http` is reached (ORYLUNEX_MCP_URL).
  const overHttp = made?.settings.http ? JSON.stringify({ mcpServers: { orylunex: made.settings.http } }, null, 2) : "";

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto w-[min(600px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      {made && (
        <>
          <h2 id={titleId} className="mb-1.5 text-base font-semibold">
            Token of {made.agent.name}
          </h2>
          <p className="mb-4 text-fg-2">
            Copy it now: it is shown this once. Lost, it is replaced by a new one, and the one before stops working.
          </p>
          <div className="mb-4 flex flex-wrap gap-2">
            <input
              ref={input}
              readOnly
              aria-label="Token"
              className="input min-w-0 flex-1 font-mono text-xs"
              value={made.token}
              onFocus={(e) => e.currentTarget.select()}
            />
            <CopyButton text={made.token} className="btn" onRefused={() => input.current?.select()} />
          </div>
          <div className="mb-1.5 flex flex-wrap items-center justify-end gap-2">
            <span className="label mr-auto">Settings of the agent's MCP client</span>
            <CopyButton text={settings} />
          </div>
          <pre
            aria-label="Settings of the agent's MCP client"
            className="mb-2 max-h-60 overflow-auto rounded-lg border border-line bg-surface-2 p-3 font-mono text-xs"
          >
            {settings}
          </pre>
          {!overHttp && (
            <p className="hint mb-5">
              For one server that many agents share, set mcp_url in config.toml, or ORYLUNEX_MCP_URL, to its address and
              restart orylunex serve: the settings over HTTP are then shown here too.
            </p>
          )}
          {overHttp && (
            <>
              <div className="mb-1.5 flex flex-wrap items-center justify-end gap-2">
                <span className="label mr-auto">Over HTTP, for an agent on another machine</span>
                <CopyButton text={overHttp} />
              </div>
              <pre
                aria-label="Settings over HTTP"
                className="mb-5 max-h-60 overflow-auto rounded-lg border border-line bg-surface-2 p-3 font-mono text-xs"
              >
                {overHttp}
              </pre>
            </>
          )}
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
