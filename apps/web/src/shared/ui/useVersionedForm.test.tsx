import { fireEvent, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/http";
import { renderApp } from "../test/render";
import { useVersionedForm } from "./useVersionedForm";

interface Note {
  id: number;
  version: number;
  text: string;
}

const conflict = (current: Note) => new ApiError("changed", 409, "version_conflict", { current });

/** A form of one field over useVersionedForm; `saved` can be replaced, as a refetch would. */
function Harness({
  save,
  initial,
}: {
  save: (base: Note | null, values: { text: string }) => Promise<Note>;
  initial: Note;
}) {
  const [saved, setSaved] = useState(initial);
  const [done, setDone] = useState<Note | null>(null);
  const form = useVersionedForm<Note, { text: string }>({
    saved,
    valuesOf: (note) => ({ text: note?.text ?? "" }),
    what: "note",
    save,
    busy: false,
    diff: (values, latest) => [{ field: "Text", mine: values.text, theirs: latest.text }],
    onSaved: setDone,
  });
  return (
    <>
      <input aria-label="Text" value={form.values.text} onChange={(e) => form.set({ text: e.target.value })} />
      <button type="button" onClick={() => void form.submit()}>
        Save
      </button>
      <button type="button" onClick={() => setSaved({ ...saved, version: saved.version + 1, text: "Refetched" })}>
        Refetch newer
      </button>
      <button type="button" onClick={() => setSaved({ ...saved, version: saved.version + 1 })}>
        Refetch same text
      </button>
      <p role="alert">{form.error}</p>
      {done && <p>Saved v{done.version}</p>}
      <a href="/elsewhere">Elsewhere</a>
      {form.dialog}
    </>
  );
}

const note: Note = { id: 1, version: 3, text: "First" };

function setup(save: (base: Note | null, values: { text: string }) => Promise<Note>) {
  renderApp(<Harness save={save} initial={note} />);
  const input = screen.getByLabelText<HTMLInputElement>("Text");
  return {
    input,
    type: (text: string) => fireEvent.change(input, { target: { value: text } }),
    save: () => fireEvent.click(screen.getByRole("button", { name: "Save" })),
  };
}

describe("useVersionedForm", () => {
  it("saves the values against the version it was loaded at", async () => {
    const save = vi.fn((base: Note | null, values: { text: string }) =>
      Promise.resolve({ id: 1, version: (base?.version ?? 0) + 1, ...values }),
    );
    const form = setup(save);
    form.type("Mine");
    form.save();
    expect(await screen.findByText("Saved v4")).toBeTruthy();
    expect(save).toHaveBeenCalledWith(note, { text: "Mine" });
  });

  it("on a conflict, keeps my values and saves them against the latest version", async () => {
    const latest = { id: 1, version: 7, text: "Theirs" };
    const save = vi
      .fn<(base: Note | null, values: { text: string }) => Promise<Note>>()
      .mockRejectedValueOnce(conflict(latest))
      .mockResolvedValueOnce({ id: 1, version: 8, text: "Mine" });
    const form = setup(save);
    form.type("Mine");
    form.save();
    fireEvent.click(await screen.findByRole("button", { name: "Keep my changes" }));
    expect(await screen.findByText("Saved v8")).toBeTruthy();
    expect(save).toHaveBeenLastCalledWith(latest, { text: "Mine" });
  });

  it("on a conflict, can load the latest version instead", async () => {
    const latest = { id: 1, version: 7, text: "Theirs" };
    const form = setup(() => Promise.reject(conflict(latest)));
    form.type("Mine");
    form.save();
    fireEvent.click(await screen.findByRole("button", { name: "Use latest version" }));
    expect(form.input.value).toBe("Theirs");
    expect(await screen.findByText("Loaded the latest version")).toBeTruthy();
  });

  it("shows another error's text on the form", async () => {
    const form = setup(() => Promise.reject(new ApiError("boom", 500)));
    form.save();
    expect((await screen.findByRole("alert")).textContent).not.toBe("");
  });

  it("follows a newer saved version while it has no edits, and not once it has", () => {
    const form = setup(() => Promise.reject(new Error("not called")));
    fireEvent.click(screen.getByRole("button", { name: "Refetch newer" }));
    expect(form.input.value).toBe("Refetched");
    form.type("Mine");
    fireEvent.click(screen.getByRole("button", { name: "Refetch newer" }));
    expect(form.input.value).toBe("Mine");
  });

  it("with edits, saves on a newer version that changed none of its fields, and keeps the version of one that did", async () => {
    const save = vi.fn((base: Note | null, values: { text: string }) =>
      Promise.resolve({ id: 1, version: (base?.version ?? 0) + 1, ...values }),
    );
    const form = setup(save);
    form.type("Mine");
    fireEvent.click(screen.getByRole("button", { name: "Refetch same text" }));
    expect(form.input.value).toBe("Mine");
    // This one changed the text: saving must go on the version the user saw, so the server reports the conflict.
    fireEvent.click(screen.getByRole("button", { name: "Refetch newer" }));
    form.save();
    expect(await screen.findByText("Saved v5")).toBeTruthy();
    expect(save).toHaveBeenCalledWith({ ...note, version: 4 }, { text: "Mine" });
  });

  it("asks before leaving only while there are unsaved changes", () => {
    const form = setup(() => Promise.reject(new Error("not called")));
    const question = () =>
      screen.queryByRole("heading", { name: "Leave without saving?" })?.closest("dialog")?.open ?? false;
    const leave = () => fireEvent.click(screen.getByRole("link", { name: "Elsewhere" }));
    form.type("Mine");
    form.type("First");
    leave();
    expect(question()).toBe(false);
    form.type("Mine");
    leave();
    expect(question()).toBe(true);
  });
});
