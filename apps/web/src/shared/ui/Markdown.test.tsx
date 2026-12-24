import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Markdown } from "./Markdown";

const show = (text: string) => render(<Markdown text={text} />).container;

describe("Markdown", () => {
  it("shows each #12 with `mention`, but not in code nor in a link", () => {
    const { container } = render(
      <Markdown
        text={"See #12, `#13`, [#14](https://x.org) and #99\n\n```\n#15\n```"}
        mention={(id) => <b data-id={id}>task {id}</b>}
      />,
    );
    expect([...container.querySelectorAll("b")].map((b) => b.dataset.id)).toEqual(["12", "99"]);
    expect(container.textContent).toContain("#13");
    expect(container.textContent).toContain("#15");
  });

  it("shows each @7 of an agent by its name, found as the server finds it", () => {
    const { container } = render(
      <Markdown
        text={"#12@7, @7 and `@7`, @8"}
        mention={(id) => <b data-id={id}>task {id}</b>}
        agent={(id) => (id === 7 ? "dev-bot" : undefined)}
      />,
    );
    // After #12, @7 follows a digit: it names no agent, as on the server.
    expect(container.textContent).toBe("task 12@7, @dev-bot and @7, @8");
  });

  it("leaves #12 as text without `mention`", () => {
    expect(show("See #12").textContent).toBe("See #12");
  });

  it("shows emphasis, code and lists", () => {
    const shown = show("**bold** and *italic* and `code`\n\n- one\n- two\n\n1. first");
    expect(shown.querySelector("strong")?.textContent).toBe("bold");
    expect(shown.querySelector("em")?.textContent).toBe("italic");
    expect(shown.querySelector("code")?.textContent).toBe("code");
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["one", "two", "first"]);
  });

  it("follows standard markdown for lines: a blank line starts a paragraph, one line break does not", () => {
    const shown = show("first line\nsame paragraph\n\nnext paragraph");
    expect([...shown.querySelectorAll("p")].map((p) => p.textContent)).toEqual([
      "first line\nsame paragraph",
      "next paragraph",
    ]);
    expect(shown.querySelector("br")).toBeNull();
  });

  it("opens web links, bare ones too, in a new tab without the page's access", () => {
    show("See [the spec](https://example.com/spec) or https://example.com/bare");
    const spec = screen.getByRole("link", { name: "the spec" });
    expect(spec.getAttribute("href")).toBe("https://example.com/spec");
    expect(spec.getAttribute("target")).toBe("_blank");
    expect(spec.getAttribute("rel")).toBe("noopener noreferrer");
    expect(screen.getByRole("link", { name: "https://example.com/bare" })).toBeTruthy();
  });

  it("shows a link that is not a web or mail address as its text", () => {
    const shown = show("[click](javascript:alert(1)) [docs](docs/overview.md) [mail](mailto:a@example.com)");
    expect([...shown.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["mail"]);
    expect(screen.getByText("docs").tagName).toBe("SPAN");
    expect(screen.getByRole("link", { name: "mail" }).getAttribute("href")).toBe("mailto:a@example.com");
  });

  it("leaves raw HTML out, and shows only the alt text of images", () => {
    const shown = show(
      '<p align="center"><img src="x.svg"></p>\n\n<script>alert(1)</script>\n\nSay <b onclick="x()">bold</b>\n\n' +
        "![logo](https://example.com/x.png) ![](https://example.com/y.png)",
    );
    expect(shown.querySelector("script, b, img, [onclick]")).toBeNull();
    expect(shown.textContent).not.toContain("<");
    expect([...shown.querySelectorAll("p")].map((p) => p.textContent)).toEqual(["Say bold", "logo "]);
  });

  it("keeps the order of headings, below the headings of the page", () => {
    show("# One\n\n## Two\n\n### Three\n\n#### Four\n\n###### Six");
    expect(screen.getAllByRole("heading").map((h) => [h.tagName, h.textContent])).toEqual([
      ["H3", "One"],
      ["H4", "Two"],
      ["H5", "Three"],
      ["H6", "Four"],
      ["H6", "Six"],
    ]);
  });

  it("leaves out a header row with no text", () => {
    const shown = show("| | |\n|---|---|\n| a | b |");
    expect(shown.querySelector("thead")).toBeNull();
    expect(screen.getAllByRole("cell").map((td) => td.textContent)).toEqual(["a", "b"]);
  });

  it("shows quotes, code blocks, tables, strikethrough and task lists", () => {
    const shown = show(
      "> quoted\n\n```\nnpm run build\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n~~old~~\n\n- [x] done",
    );
    expect(shown.querySelector("blockquote")?.textContent?.trim()).toBe("quoted");
    expect(shown.querySelector("pre code")?.textContent).toBe("npm run build\n");
    expect(screen.getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["a", "b"]);
    expect(screen.getAllByRole("cell").map((td) => td.textContent)).toEqual(["1", "2"]);
    expect(shown.querySelector("del")?.textContent).toBe("old");
    const box = screen.getByRole("checkbox", { name: "done" });
    expect(box).toBeInstanceOf(HTMLInputElement);
    expect(box instanceof HTMLInputElement && box.checked && box.disabled).toBe(true);
  });

  it("gives the offset of a task-list item when its box is ticked, unless it is saving", () => {
    const onToggle = vi.fn();
    const text = "Steps:\n\n- [ ] one\n  - [x] two\n\n> 1. [ ] quoted";
    const { rerender } = render(<Markdown text={text} onToggle={onToggle} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "one" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "two" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "quoted" }));
    expect(onToggle.mock.calls).toEqual([
      [8, true],
      [20, false],
      [text.indexOf("1."), true],
    ]);
    rerender(<Markdown text={text} onToggle={onToggle} busy />);
    const box = screen.getByRole("checkbox", { name: "one" });
    expect(box.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(box);
    expect(onToggle).toHaveBeenCalledTimes(3);
  });
});
