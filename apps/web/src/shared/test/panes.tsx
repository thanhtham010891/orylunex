import type { InboxSource } from "../ui/Inbox";

/** All that a source of Waiting for you gives, each one open. */
export const Panes = ({ source: { items, below } }: { source: InboxSource }) => (
  <>
    {items.map((item) => (
      <div key={item.key}>{item.pane}</div>
    ))}
    {below}
  </>
);
