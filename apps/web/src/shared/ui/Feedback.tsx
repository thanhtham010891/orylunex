import { useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router";
import { ApiError } from "../api/http";
import { retryFailed } from "../api/refresh";
import { Icon, type IconName } from "./Icon";
import { describeError } from "../api/errors";
import { useSectionTab } from "./sectionTab";

export function EmptyState({
  icon,
  title,
  message,
  action,
  compact = false,
}: {
  icon: IconName;
  title: string;
  message: string;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`card flex flex-col items-center text-center ${compact ? "px-6 py-8" : "px-6 py-16"}`}>
      <div className="mb-3.5 grid size-11 place-items-center rounded-xl border border-line bg-surface-2 text-fg-2 shadow-xs">
        <Icon name={icon} className="size-5" />
      </div>
      <h2 className="text-[15px] font-semibold">{title}</h2>
      <p className="mt-1 max-w-sm text-[13px] text-fg-2">{message}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function NotFound({ title = "Page not found", message = "The page you are looking for does not exist." }) {
  return (
    <EmptyState
      icon="alert"
      title={title}
      message={message}
      action={
        <Link to="/" className="btn btn-primary">
          Back to Home
        </Link>
      }
    />
  );
}

/** Renders a 404 card for missing resources, or an error card whose Retry loads the failed queries of the page again. */
export function QueryError({
  error,
  what,
  id,
  compact,
}: {
  error: unknown;
  what: string;
  id?: number;
  compact?: boolean;
}) {
  const client = useQueryClient();
  if (error instanceof ApiError && (error.status === 404 || error.status === 422)) {
    return (
      <NotFound title={`${what} not found`} message={`${what}${id ? ` #${id}` : ""} does not exist or was deleted.`} />
    );
  }
  return (
    <EmptyState
      icon="alert"
      compact={compact}
      title="Something went wrong"
      message={describeError(error)}
      action={
        <button type="button" className="btn btn-primary" onClick={() => void retryFailed(client)}>
          Retry
        </button>
      }
    />
  );
}

export function SkeletonList({ count = 4 }: { count?: number }) {
  return (
    <div className="card flex flex-col gap-2 p-2" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  );
}

export function BackLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="mb-3 flex w-fit items-center gap-1 text-[13px] font-medium text-muted hover:text-fg">
      <Icon name="arrowLeft" className="size-4" />
      {children}
    </Link>
  );
}

export interface Crumb {
  label: ReactNode;
  to?: string;
}

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-3">
      <ol className="flex flex-wrap items-center gap-1 text-[13px] text-muted">
        {items.map((item, i) => (
          <Fragment key={i}>
            {i > 0 && <Icon name="chevronRight" className="size-3.5" />}
            <li className="flex min-w-0 items-center gap-1.5">
              {item.to ? (
                <Link to={item.to} className="flex items-center gap-1.5 truncate font-medium hover:text-fg">
                  {item.label}
                </Link>
              ) : (
                <span aria-current="page" className="truncate text-fg-2">
                  {item.label}
                </span>
              )}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  crumbs,
  back,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  crumbs?: Crumb[];
  /** A `BackLink`, in place of the crumbs. */
  back?: ReactNode;
}) {
  return (
    <header className="mb-6">
      {/* Without either, their line is left free, so that the title is as high on every page. */}
      {crumbs ? <Breadcrumbs items={crumbs} /> : (back ?? <div className="lg:h-8" />)}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[22px] leading-tight font-semibold tracking-tight break-words">{title}</h1>
          {subtitle && <p className="mt-1 text-[13px] text-fg-2">{subtitle}</p>}
        </div>
        {/* At the right, also on a line of their own: a menu among them opens leftwards, and needs the room. */}
        {actions && <div className="ml-auto flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}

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
      <div className="flex h-11 items-center gap-2 border-b border-line px-4">
        <Icon name={icon} className="size-4 text-muted" />
        <h2 id={id} className="text-[13px] font-semibold">
          {title}
        </h2>
        {count !== undefined && count !== null && (
          <span className="text-xs font-medium text-muted tabular-nums">{count}</span>
        )}
        {actions && <div className="ml-auto flex items-center gap-1">{actions}</div>}
      </div>
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}
