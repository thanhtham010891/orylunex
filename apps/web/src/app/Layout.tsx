import { type CSSProperties, Suspense, useEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router";
import { useOrgToday, useSettings } from "../features/settings";
import { useLiveUpdates } from "../shared/api/liveUpdates";
import { SkeletonList } from "../shared/ui/Feedback";
import { ErrorBoundary } from "../shared/ui/ErrorBoundary";
import { CommandPalette, TimeZoneBanner, usePrefetchFinder, usePrefetchOnHover, WaitingWatch } from "./lazyPages";
import { RefreshNotice } from "./RefreshNotice";
import { Shortcuts } from "./Shortcuts";
import { Sidebar } from "./Sidebar";
import { useFoldedSidebar } from "./useFoldedSidebar";

export function Layout() {
  const { pathname, hash } = useLocation();
  const [shortcuts, setShortcuts] = useState(false);
  const [finder, setFinder] = useState(false);
  const [chosen, toggleChosen] = useFoldedSidebar();
  // A page with a column of its own beside the sidebar (the wiki) makes room for it with these classes: the sidebar is
  // folded there, unless it is opened while one is there.
  const [beside, setBeside] = useState("");
  const [opened, setOpened] = useState(false);
  if (!beside && opened) setOpened(false);
  const folded = beside ? !opened : chosen;
  const toggleFolded = () => (beside ? setOpened(!opened) : toggleChosen());
  // A new page starts at its top, unless its address names a place on it (`#comments`): the page scrolls there itself,
  // and its effects run before this one.
  const scrolledFor = useRef<string | null>(null);
  useEffect(() => {
    if (scrolledFor.current === pathname) return;
    scrolledFor.current = pathname;
    // A block body: window.scrollTo returns a Promise in current Chromium, and an effect's result is its cleanup.
    if (!hash) window.scrollTo(0, 0);
  }, [pathname, hash]);
  // A new page takes the focus, so the keyboard and screen readers start there, unless a form focused its first field.
  const main = useRef<HTMLElement>(null);
  const shown = useRef(pathname);
  useEffect(() => {
    if (shown.current === pathname) return;
    shown.current = pathname;
    if (!main.current?.contains(document.activeElement)) main.current?.focus({ preventScroll: true });
  }, [pathname]);
  // The org's zone reaches the date helpers before the pages render; queries refetch after midnight there.
  const { ready } = useOrgToday();
  const neverSaved = useSettings().data?.confirmed === false;
  useLiveUpdates();
  usePrefetchOnHover();
  usePrefetchFinder();

  return (
    <div
      className="min-h-screen lg:grid lg:grid-cols-[var(--side)_minmax(0,1fr)]"
      style={{ "--side": folded ? "56px" : "244px" } as CSSProperties}
    >
      <a
        href="#main"
        className="btn btn-primary fixed top-3 left-3 z-50 not-focus:sr-only"
        onClick={(event) => {
          event.preventDefault();
          main.current?.focus();
        }}
      >
        Skip to content
      </a>
      <Sidebar
        folded={folded}
        onFold={toggleFolded}
        onShortcuts={() => setShortcuts(true)}
        onFind={() => setFinder(true)}
      />
      <Shortcuts open={shortcuts} onOpen={setShortcuts} onFind={setFinder} onFold={toggleFolded} />
      <Suspense fallback={null}>
        <WaitingWatch />
      </Suspense>
      {finder && (
        // Suspends only when ⌘K comes before its code has loaded.
        <Suspense fallback={null}>
          <CommandPalette onClose={() => setFinder(false)} />
        </Suspense>
      )}
      <main id="main" ref={main} tabIndex={-1} className={`min-w-0 outline-none ${beside}`}>
        <RefreshNotice />
        {/* One width, one edge and one height of the title for every page: nothing jumps from one to the next. */}
        <div className="mx-auto max-w-[1280px] px-5 pt-5 pb-20 lg:px-10 lg:pt-9">
          {neverSaved && (
            <Suspense fallback={null}>
              <TimeZoneBanner />
            </Suspense>
          )}
          {ready ? (
            // Every route renders inside the shared error boundary; a lazy page shows a skeleton while it loads.
            <ErrorBoundary resetKey={pathname}>
              <Suspense fallback={<SkeletonList count={4} />}>
                <Outlet context={setBeside} />
              </Suspense>
            </ErrorBoundary>
          ) : (
            <SkeletonList count={4} />
          )}
        </div>
      </main>
    </div>
  );
}
