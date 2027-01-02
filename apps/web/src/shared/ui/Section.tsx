import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import type { IconName } from "./Icon";
import { PanelHead } from "./PanelHead";
import { useSectionTab } from "./sectionTab";

/** A card with a consistent header row: icon, title, optional count and actions. In a tab of a TabbedSection, only
 * its body: the tab names it, and its count and actions go to the tab row. */
export function Section({
  id,
  icon,
  title,
  count,
  actions,
  children,
  bodyClassName = "px-4 py-3.5",
}: {
  id: string;
  icon: IconName;
  title: string;
  count?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  bodyClassName?: string;
}) {
  const tab = useSectionTab();
  if (tab) {
    const countSlot = tab.row?.querySelector(`[data-tab-count="${tab.id}"]`);
    const actionsSlot = tab.active ? tab.row?.querySelector("[data-tab-actions]") : null;
    return (
      <>
        {countSlot && count !== undefined && count !== null && createPortal(count, countSlot)}
        {actionsSlot && actions && createPortal(actions, actionsSlot)}
        <div className={bodyClassName}>{children}</div>
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="card overflow-hidden">
      <PanelHead id={id} icon={icon} title={title} count={count} actions={actions} />
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}
