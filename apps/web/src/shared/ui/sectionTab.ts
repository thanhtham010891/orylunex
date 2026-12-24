import { createContext, useContext } from "react";

// Apart from TabbedSection, which only a task's page shows: every page has Sections, so this is in the first visit.

/** What a Section inside a tab of a TabbedSection needs: where its count and its actions go (the tab row). */
interface SectionTab {
  id: string;
  active: boolean;
  /** The tab row, once mounted: it holds each tab's count and the active tab's actions. */
  row: HTMLElement | null;
}

export const SectionTabContext = createContext<SectionTab | null>(null);

/** Set inside a tab of a TabbedSection: a Section there renders its body only (see Section in Feedback.tsx). */
export const useSectionTab = () => useContext(SectionTabContext);
