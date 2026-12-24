import { NavLink } from "react-router";
import { useIsAdmin } from "../features/account";

const TAB =
  "-mb-px flex h-9 items-center border-b-2 border-transparent px-3 text-[13px] font-medium text-fg-2 hover:text-fg aria-[current=page]:border-primary aria-[current=page]:text-fg";

/** The parts of the org's settings, each a page of its own: what everyone shares, one's own account, and, for an
 * admin, the people and the AI agents. */
export function SettingsTabs() {
  const admin = useIsAdmin();
  return (
    <nav aria-label="Settings" className="mb-6 flex gap-1 border-b border-line">
      <NavLink to="/settings" end className={TAB}>
        General
      </NavLink>
      <NavLink to="/settings/account" className={TAB}>
        Account
      </NavLink>
      {admin && (
        <>
          <NavLink to="/settings/people" className={TAB}>
            People
          </NavLink>
          <NavLink to="/settings/agents" className={TAB}>
            Agents
          </NavLink>
        </>
      )}
    </nav>
  );
}
