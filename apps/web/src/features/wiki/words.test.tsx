import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Marked, plainLine } from "./words";

const marks = (text: string, words: string) => {
  const { container } = render(<Marked text={text} words={words} />);
  expect(container.textContent).toBe(text.normalize("NFC"));
  return [...container.querySelectorAll("mark")].map((m) => m.textContent);
};

describe("Marked", () => {
  it("finds words typed without accents, as the server does, and shows the text as it is", () => {
    expect(marks("Quy tắc giảm giá, Giảm Giá", "giam gia")).toEqual(["giảm giá", "Giảm Giá"]);
    expect(marks("Đơn hàng", "don")).toEqual(["Đơn"]);
    expect(marks("Quy tắc giảm giá".normalize("NFD"), "giam")).toEqual(["giảm"]);
  });

  it("takes words typed with accents only as they are written", () => {
    expect(marks("giảm giám giam", "giảm")).toEqual(["giảm"]);
  });

  it("stays in step after a letter that is longer in small letters", () => {
    expect(marks("İstanbul plan", "plan")).toEqual(["plan"]);
  });

  it("marks nothing when the words are not there", () => {
    expect(marks("Words", "x")).toEqual([]);
  });
});

it("plainLine leaves the words of a line of markdown", () => {
  expect(plainLine("**Two** `machines`, see [the list](http://x.test/a)")).toBe("Two machines, see the list");
  expect(plainLine("| Word | Meaning |")).toBe("Word Meaning");
});
