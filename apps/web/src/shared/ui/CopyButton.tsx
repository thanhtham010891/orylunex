import { useState } from "react";

/** A Copy button for a dialog. It says beside itself whether it copied: a toast would be under the dialog, and what a
 * dialog shows once must not be taken for copied. `onRefused`: selects the text, to be copied by hand. In a row that
 * wraps, what it says has a line of its own on a small screen. `text` as a function: made only when it is copied, and
 * what was said stands as long as it is the same function. */
export function CopyButton({
  text,
  className = "btn btn-sm",
  onRefused,
}: {
  text: string | (() => string);
  className?: string;
  onRefused?: () => void;
}) {
  // What was said is about one text: another one was not copied yet.
  const [said, setSaid] = useState<{ text: string | (() => string); copied: boolean }>({ text: "", copied: false });
  function copy() {
    const refused = () => {
      setSaid({ text, copied: false });
      onRefused?.();
    };
    // Browsers offer the clipboard on https and on this computer only, not over plain http on a network.
    if (!navigator.clipboard) refused();
    else
      navigator.clipboard
        .writeText(typeof text === "string" ? text : text())
        .then(() => setSaid({ text, copied: true }), refused);
  }
  const shown = said.text === text && text !== "";
  return (
    <span className="contents">
      <span
        role="status"
        className={`self-center text-xs max-sm:order-last max-sm:not-empty:basis-full ${said.copied ? "text-success" : "text-danger"}`}
      >
        {shown && (said.copied ? "Copied" : "Not copied: select it and copy it yourself")}
      </span>
      <button type="button" className={className} onClick={copy}>
        Copy
      </button>
    </span>
  );
}
