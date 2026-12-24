import type { QueryClient } from "@tanstack/react-query";
import { projectsQuery } from "../features/projects";
import { settingsQuery } from "../features/settings";
import { signInKey } from "../shared/api/signInKey";
import { prefetchPage } from "./lazyPages";

/**
 * Asks at once for what every page waits for, before the first render: the code of the page at this address and,
 * along with the session, the settings and the projects. Not without a sign-in key, which they would be refused.
 */
export function startLoading(client: QueryClient, address: { pathname: string; search: string }) {
  prefetchPage(address);
  if (address.pathname === "/join" || signInKey() === null) return;
  void client.prefetchQuery(settingsQuery);
  void client.prefetchQuery(projectsQuery);
}
