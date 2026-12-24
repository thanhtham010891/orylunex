import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ProjectForm } from "./ProjectForm";
import { makeProject } from "./testing";

const mine = makeProject({ id: 1, name: "Mine", version: 3 });

function edit(name: string) {
  const view = renderApp(<ProjectForm project={mine} />, {
    route: "/projects/1/edit",
    path: "/projects/:projectId/edit",
  });
  const form = screen.getByRole("form", { name: "Project settings" });
  fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: name } });
  fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
  return view;
}

describe("ProjectForm", () => {
  it("writes the description in markdown, and previews it", async () => {
    renderApp(<ProjectForm project={null} />, { route: "/projects/new", path: "/projects/new" });
    const form = screen.getByRole("form", { name: "New project" });
    fireEvent.change(within(form).getByLabelText(/^Description/), { target: { value: "A **new** site" } });
    fireEvent.click(within(form).getByRole("tab", { name: "Preview" }));
    expect((await within(form).findByText("new")).tagName).toBe("STRONG");
  });

  it("takes a pasted description whole, and says what to remove past the limit instead of saving", () => {
    const calls = fakeApi({});
    renderApp(<ProjectForm project={null} />, { route: "/projects/new", path: "/projects/new" });
    const form = screen.getByRole("form", { name: "New project" });
    fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "Website" } });
    const description = within(form).getByLabelText<HTMLTextAreaElement>(/^Description/);
    // No maxLength: the browser would cut a paste without a word.
    expect(description.maxLength).toBe(-1);
    fireEvent.change(description, { target: { value: "x".repeat(50_001) } });
    fireEvent.click(within(form).getByRole("button", { name: "Create project" }));
    expect(within(form).getByText("At most 50,000 characters: remove 1.")).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  it("saves with the version it was loaded at, then goes to the project", async () => {
    const calls = fakeApi({
      "PATCH /api/projects/1": ({ body }) => ({ body: makeProject({ ...(body as object), version: 4 }) }),
    });
    edit("Renamed");
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/1");
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ name: "Renamed", version: 3 }),
    ]);
  });

  it("after a conflict, keeps my changes and saves them against the latest version", async () => {
    let saves = 0;
    const calls = fakeApi({
      "PATCH /api/projects/1": ({ body }) =>
        ++saves === 1
          ? { status: 409, body: { code: "version_conflict", current: makeProject({ name: "Theirs", version: 5 }) } }
          : { body: makeProject({ ...(body as object), version: 6 }) },
    });
    edit("My name");
    const dialog = await screen.findByTestId("conflict-dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep my changes" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/1");
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ name: "My name", version: 3 }),
      expect.objectContaining({ name: "My name", version: 5 }),
    ]);
  });

  it("shows a duplicate name at the name field", async () => {
    fakeApi({ "PATCH /api/projects/1": () => ({ status: 409, body: { code: "duplicate_name" } }) });
    edit("Taken");
    const form = screen.getByRole("form", { name: "Project settings" });
    await waitFor(() => expect(within(form).getByLabelText(/^Name/).getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("A project with this name already exists. Choose another name.")).toBeTruthy();
  });

  it("shows a code taken by another project at the code field", async () => {
    fakeApi({
      "PATCH /api/projects/1": () => ({ status: 409, body: { code: "duplicate_name", field: "code" } }),
    });
    edit("Mine");
    const form = screen.getByRole("form", { name: "Project settings" });
    await waitFor(() =>
      expect(within(form).getByRole("textbox", { name: /^Code/ }).getAttribute("aria-invalid")).toBe("true"),
    );
    expect(screen.getByText("Another project has this code. Choose another code.")).toBeTruthy();
    expect(within(form).getByLabelText(/^Name/).getAttribute("aria-invalid")).toBe("false");
  });

  it("refuses a code agents could not use, or none, without asking the server", async () => {
    const calls = fakeApi({});
    renderApp(<ProjectForm project={mine} />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    const form = screen.getByRole("form", { name: "Project settings" });
    const code = within(form).getByRole<HTMLInputElement>("textbox", { name: /^Code/ });
    fireEvent.change(code, { target: { value: "9x" } });
    expect(code.value).toBe("9X");
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("2 to 10 letters A-Z, digits or '-', starting with a letter.")).toBeTruthy();
    fireEvent.change(code, { target: { value: "" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Code is required.")).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("creates a project without a code for the server to make one, or with the code given", async () => {
    const calls = fakeApi({
      "POST /api/projects": ({ body }) => ({ status: 201, body: makeProject({ ...(body as object), id: 9 }) }),
    });
    const create = (code: string) => {
      const view = renderApp(<ProjectForm project={null} />, { route: "/projects/new", path: "/projects/new" });
      const form = screen.getByRole("form", { name: "New project" });
      fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "Website" } });
      fireEvent.change(within(form).getByRole("textbox", { name: /^Code/ }), { target: { value: code } });
      fireEvent.click(within(form).getByRole("button", { name: "Create project" }));
      return view;
    };
    const first = create("");
    await screen.findByTestId("landed");
    first.unmount();
    create("web");
    await screen.findByTestId("landed");
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([
      { name: "Website", description: "", color: "indigo" },
      { name: "Website", description: "", color: "indigo", code: "WEB" },
    ]);
  });

  it("refuses an empty name without asking the server", async () => {
    const calls = fakeApi({});
    edit("  ");
    expect(await screen.findByText("Name is required.")).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("follows a newer version (statuses saved below) while it has no edits", async () => {
    fakeApi({});
    /** The project as its query has it: "Refetch" brings a newer version. */
    function Page() {
      const [project, setProject] = useState(mine);
      return (
        <>
          <button type="button" onClick={() => setProject(makeProject({ id: 1, name: "Renamed", version: 4 }))}>
            Refetch
          </button>
          <ProjectForm project={project} />
        </>
      );
    }
    renderApp(<Page />);
    fireEvent.click(screen.getByRole("button", { name: "Refetch" }));
    const form = screen.getByRole("form", { name: "Project settings" });
    await waitFor(() => expect(within(form).getByLabelText<HTMLInputElement>(/^Name/).value).toBe("Renamed"));
  });
});
