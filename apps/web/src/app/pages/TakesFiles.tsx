import type { DragEvent, ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";

const files = (event: DragEvent) => event.dataTransfer.types.includes("Files");

/** The page of a task, or of the wiki. A file dragged over it opens the Attachments tab, where it is dropped, except
 * over the comments or while its text is being written: their boxes take it too. Dropped anywhere else, it is ignored,
 * rather than opened by the browser in place of the page. */
export function TakesFiles({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <div
      onDragOver={(event) => {
        if (!files(event)) return;
        event.preventDefault();
        const taken =
          (event.target instanceof Element && event.target.closest("#comments")) ||
          event.currentTarget.querySelector("[role=tabpanel]:not([hidden]) [data-takes-files]");
        if (!taken && location.hash !== "#attachments")
          void navigate({ hash: "#attachments" }, { replace: true, state: location.state as unknown });
      }}
      onDrop={(event) => {
        if (files(event)) event.preventDefault();
      }}
    >
      {children}
    </div>
  );
}
