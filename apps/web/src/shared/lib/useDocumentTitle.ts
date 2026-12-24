import { useEffect } from "react";

// The tab's title has two authors: the page names it, the sidebar counts what waits. Both are written here.
let named = "";
let waiting = 0;

function write() {
  const title = named ? `${named} · Orylunex` : "Orylunex";
  document.title = waiting ? `(${waiting}) ${title}` : title;
}

export function useDocumentTitle(title: string) {
  useEffect(() => {
    named = title;
    write();
  }, [title]);
}

/** Starts the title of every page with a number, while there is one: seen from another tab. */
export function useTitleCount(count: number) {
  useEffect(() => {
    waiting = count;
    write();
    return () => {
      waiting = 0;
      write();
    };
  }, [count]);
}
