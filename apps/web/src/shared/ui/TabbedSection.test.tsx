import { fireEvent, screen, within } from "@testing-library/react";
import { Link, useLocation } from "react-router";
import { describe, expect, it, onTestFinished } from "vitest";
import { renderApp } from "../test/render";
import { Section } from "./Feedback";
import { TabbedSection } from "./TabbedSection";

function Panel({ name, count }: { name: string; count?: number }) {
  return (
    <Section
      id={`${name}-heading`}
      icon="file"
      title={name}
      count={count}
      actions={
        <button type="button" className="btn">
          {`Edit ${name}`}
        </button>
      }
    >
      <p>{`${name} body`}</p>
    </Section>
  );
}

/** The URL's hash, to see what a tab writes there. */
function Hash() {
  return <output aria-label="hash">{useLocation().hash}</output>;
}

const show = (route = "/tasks/3") =>
  renderApp(
    <>
      <TabbedSection
        label="Task details"
        tabs={[
          { id: "notes", icon: "file", title: "Notes", content: <Panel name="Notes" /> },
          { id: "activity", icon: "rotate", title: "Activity", content: <Panel name="Activity" count={3} /> },
          { id: "links", icon: "link", title: "Links", content: <Panel name="Links" /> },
        ]}
      />
      <Hash />
    </>,
    { route },
  );
const hash = () => screen.getByRole("status", { name: "hash" }).textContent;

describe("TabbedSection", () => {
  it("shows one tab, with its actions in the tab row and every count on its tab", () => {
    show();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.getAttribute("aria-selected"))).toEqual(["true", "false", "false"]);
    expect(screen.getByRole("tabpanel", { name: /^Notes/ }).textContent).toBe("Notes body");
    expect(screen.getByText("Activity body").closest<HTMLElement>("[role=tabpanel]")?.hidden).toBe(true);
    expect(screen.getByRole("tab", { name: /^Activity/ }).textContent).toBe("Activity3");
    expect(screen.getByRole("button", { name: "Edit Notes" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit Activity" })).toBeNull();
    // A Section in a tab is not a card of its own.
    expect(screen.queryByRole("heading", { name: "Notes" })).toBeNull();
  });

  it("switches with a click, and with the arrow keys, Home and End", () => {
    show();
    fireEvent.click(screen.getByRole("tab", { name: /^Activity/ }));
    expect(within(screen.getByRole("tabpanel")).getByText("Activity body")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit Activity" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit Notes" })).toBeNull();

    const selected = () => screen.getByRole("tab", { selected: true });
    fireEvent.keyDown(selected(), { key: "ArrowRight" });
    expect(selected().textContent).toBe("Links");
    expect(document.activeElement).toBe(selected());
    fireEvent.keyDown(selected(), { key: "ArrowRight" });
    expect(selected().textContent).toBe("Notes"); // wraps around
    fireEvent.keyDown(selected(), { key: "End" });
    expect(selected().textContent).toBe("Links");
    fireEvent.keyDown(selected(), { key: "Home" });
    expect(selected().textContent).toBe("Notes");
    fireEvent.keyDown(selected(), { key: "ArrowLeft" });
    expect(selected().textContent).toBe("Links");
    // Only the selected tab is in the tab order.
    expect(screen.getAllByRole("tab").map((t) => t.tabIndex)).toEqual([-1, -1, 0]);
  });

  it("names the shown tab in the URL's hash", () => {
    show();
    expect(hash()).toBe(""); // the first tab needs none
    fireEvent.click(screen.getByRole("tab", { name: /^Activity/ }));
    expect(hash()).toBe("#activity");
    fireEvent.keyDown(screen.getByRole("tab", { selected: true }), { key: "ArrowRight" });
    expect(hash()).toBe("#links");
  });

  it("opens, and scrolls to, the tab the URL's hash names, without a focus ring", () => {
    const scrolled: Element[] = [];
    // jsdom has no scrollIntoView: a stand-in that records what scrolls, removed after the test.
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this);
    };
    onTestFinished(() => {
      delete (Element.prototype as Partial<Element>).scrollIntoView;
    });
    show("/tasks/3#activity");
    const tab = screen.getByRole("tab", { selected: true });
    expect(tab.textContent).toBe("Activity3");
    expect(scrolled).toEqual([tab]);
    expect(document.activeElement).not.toBe(tab); // focused by script, the browser would draw the keyboard's ring
    expect(within(screen.getByRole("tabpanel")).getByText("Activity body")).toBeTruthy();
  });

  it("keeps the tab shown when the hash names a place elsewhere on the page", () => {
    renderApp(
      <>
        <TabbedSection
          label="Task details"
          tabs={[
            { id: "notes", icon: "file", title: "Notes", content: <Panel name="Notes" /> },
            { id: "links", icon: "link", title: "Links", content: <Panel name="Links" /> },
          ]}
        />
        <Link to={{ hash: "#comments" }}>To the comments</Link>
      </>,
      { route: "/tasks/3#links" },
    );
    fireEvent.click(screen.getByRole("link", { name: "To the comments" }));
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Links");
  });

  it("opens the first tab for a hash it does not know", () => {
    show("/tasks/3#nothing");
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Notes");
  });
});
