import { useEffect, useRef } from "react";
import { CopyButton } from "../../shared/ui/CopyButton";
import type { OrbitFile } from "./types";

/** The orbit file as it was written, to copy or download, and how to use it. It is kept nowhere. The focus goes to it:
 * the button that wrote it lost it. */
export function WrittenFile({ written }: { written: OrbitFile }) {
  const { text, filename } = written;
  const section = useRef<HTMLElement>(null);
  const shown = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    section.current?.focus();
  }, []);

  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: "application/toml" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section ref={section} tabIndex={-1} aria-label={`The file ${filename}`} className="mt-2 outline-none">
      <textarea
        ref={shown}
        readOnly
        aria-label={filename}
        className="input h-60 w-full font-mono text-xs"
        value={text}
      />
      <p className="hint mt-2">
        Keep it in a folder of its own, outside any git repository. There, run{" "}
        <code className="font-mono text-xs">chmod 600 {filename} && orylunex orbit</code>. It asks you its questions in
        that terminal. In a checkout of Orylunex, the command is{" "}
        <code className="font-mono text-xs">uv run orylunex orbit -f</code> and the file's full path.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className="btn btn-sm" onClick={download}>
          Download
        </button>
        <CopyButton text={text} onRefused={() => shown.current?.select()} />
      </div>
    </section>
  );
}
