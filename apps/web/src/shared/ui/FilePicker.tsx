import { type MouseEvent, useRef } from "react";
import type { NamedFile, TextFiles } from "../lib/fileLinks";
import { Icon } from "./Icon";
import { MENU_ITEM, MoreMenu } from "./MoreMenu";

const LABEL = "Attach a file";

/** The paperclip of a text's toolbar: names a file there is, or uploads new ones. With none yet it goes straight to
 * choosing one from disk. */
export function FilePicker({
  files,
  disabled,
  onPick,
  onUpload,
}: {
  files: TextFiles;
  disabled?: boolean;
  onPick: (file: NamedFile) => void;
  onUpload: (files: File[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const busy = disabled || files.adding !== null;
  const browse = () => input.current?.click();
  const close = (event: MouseEvent) => event.currentTarget.closest("details")?.removeAttribute("open");
  const face = <Icon name="paperclip" className="size-3.5" />;
  const button = "btn btn-ghost btn-icon size-7 text-fg-2";
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        accept={files.accept}
        className="sr-only"
        aria-label="Choose files for the text"
        tabIndex={-1}
        onChange={(e) => {
          onUpload([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />
      {files.options.length === 0 || busy ? (
        <button type="button" className={button} aria-label={LABEL} title={LABEL} disabled={busy} onClick={browse}>
          {face}
        </button>
      ) : (
        <MoreMenu label={LABEL} trigger={face} triggerClassName={button}>
          <div className="max-h-36 w-60 overflow-y-auto">
            <button
              type="button"
              className={MENU_ITEM}
              onClick={(e) => {
                close(e);
                browse();
              }}
            >
              <Icon name="upload" className="size-4 shrink-0 text-muted" />
              Upload a file…
            </button>
            {files.options.map((file) => (
              <button
                key={file.id}
                type="button"
                className={MENU_ITEM}
                title={file.name}
                onClick={(e) => {
                  close(e);
                  onPick(file);
                }}
              >
                <Icon name="file" className="size-4 shrink-0 text-muted" />
                <span className="truncate">{file.name}</span>
              </button>
            ))}
          </div>
        </MoreMenu>
      )}
    </>
  );
}
