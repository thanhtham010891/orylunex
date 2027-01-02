import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

interface Props {
  id?: string;
  icon: IconName;
  title: string;
  count?: ReactNode;
  actions?: ReactNode;
  /** In a card with a padding of its own, as a form: over its whole width. */
  padded?: boolean;
}

/** The top of a card: says what the card is about, on a ground of its own. */
export function PanelHead({ id, icon, title, count, actions, padded = false }: Props) {
  return (
    <div
      className={`flex min-h-12 items-center gap-2.5 rounded-t-xl border-b border-line bg-surface-2 px-4 py-1.5 ${padded ? "-mx-4 -mt-5" : ""}`}
    >
      <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary">
        <Icon name={icon} className="size-4" />
      </span>
      <h2 id={id} className="min-w-0 text-[15px] font-semibold break-words text-fg">
        {title}
      </h2>
      {count !== undefined && count !== null && (
        <span className="text-xs font-medium text-muted tabular-nums">{count}</span>
      )}
      {actions && <div className="ml-auto flex items-center gap-1">{actions}</div>}
    </div>
  );
}
