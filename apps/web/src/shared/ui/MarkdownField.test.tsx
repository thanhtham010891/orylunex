import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { MarkdownField } from "./MarkdownField";

function Editor({ start = "", onKeyDown }: { start?: string; onKeyDown?: () => void }) {
  const [value, setValue] = useState(start);
  return <MarkdownField aria-label="Description" value={value} onChange={setValue} onKeyDown={onKeyDown} />;
}

function select(area: HTMLTextAreaElement, start: number, end: number) {
  area.focus();
  area.setSelectionRange(start, end);
}

function Mentioning() {
  const [value, setValue] = useState("");
  const [query, setQuery] = useState<string | null>(null);
  const options = query ? [{ id: 5, title: `Write ${query}`, detail: "Website" }] : [];
  return (
    <MarkdownField
      aria-label="Description"
      value={value}
      onChange={setValue}
      mentions={{ options, onQuery: setQuery }}
    />
  );
}

describe("MarkdownField", () => {
  it("offers tasks while a mention is typed, and writes the one chosen", () => {
    render(<Mentioning />);
    const area = screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" });
    area.focus();
    fireEvent.change(area, { target: { value: "See #", selectionStart: 5 } });
    expect(screen.queryByRole("option")).toBeNull();
    fireEvent.change(area, { target: { value: "See #rep", selectionStart: 8 } });
    expect(screen.getByRole("option", { name: /Write rep/ })).toBeTruthy();
    fireEvent.keyDown(area, { key: "Enter" });
    expect(area.value).toBe("See #5 ");
    expect(screen.queryByRole("option")).toBeNull();
  });

  it("moves through the offer with the arrows, writes a clicked one, and closes it when the field is left", () => {
    const onBlur = vi.fn();
    function Field() {
      const [value, setValue] = useState("");
      const options = [
        { id: 5, title: "Write" },
        { id: 6, title: "Read" },
      ];
      return (
        <MarkdownField
          aria-label="Description"
          value={value}
          onChange={setValue}
          onBlur={onBlur}
          mentions={{ options, onQuery: () => {} }}
        />
      );
    }
    render(<Field />);
    const area = screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" });
    area.focus();
    fireEvent.change(area, { target: { value: "#r", selectionStart: 2 } });
    const chosen = () => screen.getByRole("option", { selected: true }).textContent;
    expect(chosen()).toBe("#5Write");
    fireEvent.keyDown(area, { key: "ArrowDown" });
    expect(chosen()).toBe("#6Read");
    fireEvent.keyDown(area, { key: "ArrowDown" });
    expect(chosen()).toBe("#5Write");
    fireEvent.keyDown(area, { key: "ArrowUp" });
    expect(chosen()).toBe("#6Read");
    fireEvent.mouseEnter(screen.getByRole("option", { name: /Write/ }));
    expect(chosen()).toBe("#5Write");
    fireEvent.click(screen.getByRole("option", { name: /Read/ }));
    expect(area.value).toBe("#6 ");

    fireEvent.change(area, { target: { value: "#6 #w", selectionStart: 5 } });
    expect(screen.getAllByRole("option")).toHaveLength(2);
    fireEvent.blur(area);
    expect(screen.queryByRole("option")).toBeNull();
    expect(onBlur).toHaveBeenCalled();
  });

  it("closes the offer on Escape without leaving the field", () => {
    const onKeyDown = vi.fn();
    function Field() {
      const [value, setValue] = useState("");
      return (
        <MarkdownField
          aria-label="Description"
          value={value}
          onChange={setValue}
          onKeyDown={onKeyDown}
          mentions={{ options: [{ id: 5, title: "Write" }], onQuery: () => {} }}
        />
      );
    }
    render(<Field />);
    const area = screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" });
    area.focus();
    fireEvent.change(area, { target: { value: "#wr", selectionStart: 3 } });
    expect(screen.getByRole("option")).toBeTruthy();
    fireEvent.keyDown(area, { key: "Escape" });
    expect(screen.queryByRole("option")).toBeNull();
    expect(onKeyDown).not.toHaveBeenCalled();
  });

  it("formats the selection with a button, and keeps it selected", () => {
    render(<Editor start="make it loud" />);
    const area = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    select(area, 8, 12);
    fireEvent.click(screen.getByRole("button", { name: "Bold (Ctrl+B)" }));
    expect(area.value).toBe("make it **loud**");
    expect([area.selectionStart, area.selectionEnd]).toEqual([10, 14]);
    expect(document.activeElement).toBe(area);

    select(area, 0, 0);
    fireEvent.click(screen.getByRole("button", { name: "Task list" }));
    expect(area.value).toBe("- [ ] make it **loud**");
  });

  it("makes bold and italic with Ctrl or ⌘, and passes the other keys on", () => {
    const other = vi.fn();
    render(<Editor start="word" onKeyDown={other} />);
    const area = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    select(area, 0, 4);
    fireEvent.keyDown(area, { key: "b", ctrlKey: true });
    expect(area.value).toBe("**word**");
    fireEvent.keyDown(area, { key: "i", metaKey: true });
    expect(area.value).toBe("**_word_**");
    expect(other).not.toHaveBeenCalled();
    fireEvent.keyDown(area, { key: "Enter", ctrlKey: true });
    expect(other).toHaveBeenCalledOnce();
  });

  it("previews the text as it will be shown, and goes back to it", async () => {
    render(<Editor start={"## Plan\n\n- [ ] **first**"} />);
    fireEvent.click(screen.getByRole("tab", { name: "Preview" }));
    expect(await screen.findByRole("heading", { name: "Plan" })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "first" })).toBeTruthy();
    // The textarea stays, hidden; the format buttons go.
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("toolbar", { name: "Format" })).toBeNull();
    expect(screen.getByRole("tab", { name: "Preview" }).getAttribute("aria-selected")).toBe("true");

    fireEvent.keyDown(screen.getByRole("tab", { name: "Preview" }), { key: "ArrowLeft" });
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Write" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" }).value).toContain("## Plan");
  });

  it("says when there is nothing to preview", () => {
    render(<Editor start="   " />);
    fireEvent.click(screen.getByRole("tab", { name: "Preview" }));
    expect(screen.getByText("Nothing to preview.")).toBeTruthy();
  });
});
