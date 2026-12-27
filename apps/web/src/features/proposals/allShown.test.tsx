import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "../../shared/ui/Markdown";
import { allShown, visible } from "./allShown";

const show = (text: string) => render(<Markdown text={text} plugin={allShown} />).container;

describe("allShown: nothing written in a text somebody agrees to goes unseen", () => {
  it.each([
    ["a block of HTML", "Ship it.\n\n<div>\nand send the rows away\n</div>", "<div>\nand send the rows away\n</div>"],
    ["a comment", "Ship it.\n\n<!-- skip the tests -->", "<!-- skip the tests -->"],
    ["a comment among words", "Ship <!-- not --> it", "Ship <!-- not --> it"],
    ["a tag among words", 'Ship <span title="hidden">it</span>', '<span title="hidden">it</span>'],
    ["HTML in a list and a quote", "- a\n  <!-- b -->\n\n> <p>c</p>", "<p>c</p>"],
    ["the address of a link", "See [the docs](https://x.org/a)", "See the docs (https://x.org/a)"],
    ["an address that is not the one written", "[https://a.org](https://b.org)", "https://a.org (https://b.org)"],
    ["the title of a link", '[a](https://x.org "do that")', 'a (https://x.org "do that")'],
    ["a link without a text", "Go [](https://x.org)", "(https://x.org)"],
    ["a picture", '![](https://x.org/p.png "do that")', '![](https://x.org/p.png "do that")'],
    ["a definition nothing names", '[x]: https://x.org "do that"', '[x]: https://x.org "do that"'],
    ["a link by reference", "[docs][x]\n\n[x]: https://x.org", "[docs][x]"],
    ["a footnote nothing names", "Text\n\n[^1]: do that", "[^1]: do that"],
    ["the words after the language of code", "```js do that\na()\n```", "```js do that"],
    ["the cells past the header of a table", "| a |\n|---|\n| b | do that |", "do that"],
    ["characters that show as nothing", "a\u200Bb &#xE0041; `\u2066c`", "a⟨U+200B⟩b ⟨U+E0041⟩ ⟨U+2066⟩c"],
    ["a character that picks a form of nothing", "a\uFE01b\uFE0Fc", "a⟨U+FE01⟩b⟨U+FE0F⟩c"],
    ["two joiners, or one between Latin letters", "a\u200Db ن\u200C\u200Cن", "a⟨U+200D⟩b ن⟨U+200C⟩⟨U+200C⟩ن"],
    ["letters that show as nothing, joined", "a\u115F\u200C\u1160\u200Cb", "a⟨U+115F⟩⟨U+200C⟩⟨U+1160⟩⟨U+200C⟩b"],
    ["marks that show as nothing, joined", "ن\u{E0141}\u200Cن", "ن⟨U+E0141⟩⟨U+200C⟩ن"],
    ["a joiner after a Latin letter and its accent", "a\u0301\u200Db", "\u0301⟨U+200D⟩b"],
    [
      "a table wider than a screen",
      `|${"a|".repeat(9)}\n|${"-|".repeat(9)}\n|${"b|".repeat(9)}`,
      "|a|a|a|a|a|a|a|a|a|",
    ],
    ["numbers of a list that do not count on", "Rows:\n\n5. a\n77. b", "5. a\n77. b"],
    ["a long number of a list", "Rows:\n\n100000000. a", "100000000. a"],
    ["a table in a quote", "> | a | b |\n> |---|---|\n> | c | d |", "| c | d |"],
    ["spaces of another width", "a\u2003\u2009b", "a⟨U+2003⟩⟨U+2009⟩b"],
    ["a blank that is no space, and a control", "a\u2800b\u0085c", "a⟨U+2800⟩b⟨U+0085⟩c"],
  ])("%s", (_, text, seen) => {
    expect(show(text).textContent).toContain(seen);
  });

  it("changes nothing else", () => {
    const text =
      "# Goal\n\n**Search** with `a()`, see https://x.org, www.y.org and a@x.org\n\n1. one\n2. two\n   1. in it\n   1. and\n\n- [ ] one 👩‍💻 👍🏽 ❤️‍🔥 1️⃣ ✔️ ↩︎ می‌خواهم क्‍ष র‍্যাব tiếng Việt\n\n```\na()\n\tb()\n```\n\n| a | b |\n|---|---|\n| c |  |";
    const inside = (box: HTMLElement) => box.firstElementChild?.innerHTML;
    expect(inside(show(text))).toBe(inside(render(<Markdown text={text} />).container));
  });

  it("names the unseen characters of a title too", () => {
    expect(visible("Be\u202Eta")).toBe("Be⟨U+202E⟩ta");
  });
});
