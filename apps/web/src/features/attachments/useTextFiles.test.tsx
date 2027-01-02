import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { Markdown } from "../../shared/ui/Markdown";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useState } from "react";
import type { Attachment } from "./types";
import { filesOf, useTextFiles } from "./useTextFiles";

const attachment = (id: number, filename: string, content_type: string): Attachment => ({
  id,
  task_id: 3,
  filename,
  content_type,
  size: 10,
  sha256: "",
  created_at: "2026-12-01T00:00:00+00:00",
  added_by: null,
});
const LIST = "GET /api/tasks/3/attachments";

function Shown({ text }: { text: string }) {
  return <Markdown text={text} file={useTextFiles(3).show} />;
}

function Field() {
  const [value, setValue] = useState("See");
  return <MarkdownField aria-label="Text" value={value} onChange={setValue} files={useTextFiles(3)} />;
}
const field = () => screen.getByLabelText<HTMLTextAreaElement>("Text");

describe("the files of a text", () => {
  it("are links to their page, images are shown, and a deleted one keeps its name", async () => {
    fakeApi({
      [LIST]: () => [attachment(1, "plan.md", "text/markdown"), attachment(2, "dot.png", "image/png")],
      "GET /api/tasks/3/attachments/2/content": () => "png",
    });
    const { container } = renderApp(
      <Shown text="[the plan](attachment:1) ![a dot](attachment:2) [old.md](attachment:9) [x](/tasks/1)" />,
    );
    const link = await screen.findByRole("link", { name: "the plan" });
    expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual(["/tasks/3/files/1", "_blank"]);
    expect((await screen.findByRole("img", { name: "a dot" })).getAttribute("src")).toMatch(/^blob:/);
    expect(container.textContent).toContain("old.md (deleted file)");
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });

  it("open from the history that says they were attached, until they are deleted", async () => {
    const later = { ...attachment(2, "log.txt", "text/plain"), created_at: "2026-12-02T00:00:00+00:00" };
    fakeApi({ [LIST]: () => [attachment(1, "log.txt", "text/plain"), later] });
    const { attached } = filesOf(3);
    renderApp(
      <>
        {attached("log.txt", later.created_at)}
        {attached("log.txt", "2026-12-03T00:00:00+00:00")}
      </>,
    );
    expect((await screen.findByRole("link", { name: "log.txt" })).getAttribute("href")).toBe("/tasks/3/files/2");
    expect(screen.getByText("“log.txt”")).toBeTruthy();
  });

  it("are chosen from those there are", async () => {
    fakeApi({ [LIST]: () => [attachment(1, "plan.md", "text/markdown")] });
    renderApp(<Field />);
    field().setSelectionRange(3, 3);
    fireEvent.click(await screen.findByRole("button", { name: "plan.md" }));
    expect(field().value).toBe("See [plan.md](attachment:1) ");
  });

  it("are uploaded when dropped or pasted, then named; text pasted with a picture of it stays text", async () => {
    const calls = fakeApi({
      [LIST]: () => ({ body: [] }),
      "POST /api/tasks/3/attachments": () => ({ body: attachment(5, "image.png", "image/png"), status: 201 }),
    });
    renderApp(<Field />);
    const files = [new File(["x"], "image.png", { type: "image/png" })];
    field().setSelectionRange(3, 3);
    fireEvent.paste(field(), { clipboardData: { files, types: ["text/plain", "Files"] } });
    fireEvent.drop(field(), { dataTransfer: { files, types: ["Files"] } });
    await waitFor(() => expect(field().value).toBe("See ![image.png](attachment:5) "));
    fireEvent.paste(field(), { clipboardData: { files, types: ["Files"] } });
    await waitFor(() => expect(field().value.match(/attachment:5/g)).toHaveLength(2));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
  });

  it("that could not be uploaded are not named", async () => {
    fakeApi({ [LIST]: () => ({ body: [] }) });
    renderApp(<Field />);
    const files = [new File(["x"], "run.exe")];
    fireEvent.drop(field(), { dataTransfer: { files, types: ["Files"] } });
    expect(await within(document.body).findByText('"run.exe": file type not allowed.')).toBeTruthy();
    expect(field().value).toBe("See");
  });

  it("are called by their file name where the text gives them none", async () => {
    fakeApi({
      [LIST]: () => [attachment(2, "dot.png", "image/png")],
      "GET /api/tasks/3/attachments/2/content": () => "png",
    });
    renderApp(<Shown text="![](attachment:2)" />);
    expect(await screen.findByRole("img", { name: "dot.png" })).toBeTruthy();
  });
});
