import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from "react";

interface Props {
  open: boolean;
  title: string;
  message: string;
  confirmText?: string;
  cancelText?: string;
  busy?: boolean;
  /** The confirm button is red (default) for destructive actions. */
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: ReactNode;
}

/** Modal confirmation built on the native <dialog> element (focus trap and Escape handling included). */
export function ConfirmDialog({
  open,
  title,
  message,
  confirmText = "Delete",
  cancelText = "Cancel",
  busy,
  danger = true,
  onConfirm,
  onCancel,
  children,
}: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const messageId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  // Taken off the page while open: only a dialog that is closed gives the focus back to what opened it.
  useLayoutEffect(() => {
    const dialog = ref.current;
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={messageId}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      className="m-auto w-[min(440px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      <h2 id={titleId} className="mb-1.5 text-base font-semibold">
        {title}
      </h2>
      <p id={messageId} className="mb-5 break-words text-fg-2">
        {message}
      </p>
      {children}
      <div className="flex justify-end gap-2.5">
        <button type="button" className="btn" onClick={onCancel}>
          {cancelText}
        </button>
        <button
          type="button"
          className={danger ? "btn btn-danger" : "btn btn-primary"}
          disabled={busy}
          onClick={onConfirm}
        >
          {confirmText}
        </button>
      </div>
    </dialog>
  );
}
