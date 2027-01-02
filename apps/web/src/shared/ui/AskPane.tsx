import type { ReactNode } from "react";
import { Avatar } from "./Avatar";

/**
 * One thing that waits for an answer, where it is what the page or its card is about: what is asked, who asks, what it is
 * about, and after all of it the answers. `above`: a word before all of it.
 */
export function AskPane({
  labelledBy,
  title,
  titleId,
  by,
  line,
  above,
  answers,
  children,
}: {
  labelledBy: string;
  title?: string;
  titleId?: string;
  /** The name of who asks. */
  by: string;
  line: ReactNode;
  above?: ReactNode;
  answers: ReactNode;
  children: ReactNode;
}) {
  return (
    <article aria-labelledby={labelledBy} className="flex min-w-0 flex-1 flex-col">
      <div className="min-w-0 flex-1 px-4 py-5 lg:px-7 lg:py-6">
        {above}
        {title && (
          <h2 id={titleId} className="text-xl leading-snug font-semibold tracking-tight break-words">
            {title}
          </h2>
        )}
        <div className={`flex items-center gap-2.5 ${title ? "mt-3" : ""}`}>
          <Avatar name={by} />
          <div className="min-w-0 text-[13px] break-words text-muted">{line}</div>
        </div>
        <div className="mt-4 border-t border-line pt-5 empty:hidden">{children}</div>
      </div>
      <div className="border-t border-line bg-surface-2 px-4 py-3.5 lg:px-7">{answers}</div>
    </article>
  );
}
