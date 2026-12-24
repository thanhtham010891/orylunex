import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Link, Route, Routes } from "react-router";
import { SessionBoundary } from "../features/account";
import { makeSession } from "../features/account/testing";
import { makeProject } from "../features/projects/testing";
import { makeTask } from "../features/tasks/testing";
import { keepSignInKey } from "../shared/api/signInKey";
import { keys } from "../shared/api/keys";
import { fakeApi, renderApp } from "../shared/test/render";
import { usePrefetchOnHover } from "./lazyPages";
import { ProjectPage } from "./pages/TaskListPage";
import { startLoading } from "./startLoading";

afterEach(() => {
  keepSignInKey(null);
  vi.useRealTimers();
});

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

describe("startLoading", () => {
  const asked = (pathname: string) => {
    const calls = fakeApi({ "GET /api/settings": () => ({}), "GET /api/projects": () => [] });
    startLoading(client(), { pathname, search: "" });
    return calls.map((c) => c.path);
  };

  it("asks for the settings and the projects at once when this browser has a sign-in key", () => {
    keepSignInKey("a key");
    expect(asked("/tasks")).toEqual(["/api/settings", "/api/projects"]);
  });

  it("asks for nothing signed out, before the setup, or to join", () => {
    expect(asked("/tasks")).toEqual([]);
    keepSignInKey("a key");
    expect(asked("/join")).toEqual([]);
  });

  it("leaves nothing refused behind: the pages load once somebody signs in", async () => {
    keepSignInKey("an old key");
    let signedIn = false;
    const out = { status: 401, body: { code: "signed_out", detail: "Signed out" } };
    fakeApi({
      "GET /api/session": () => (signedIn ? makeSession() : out),
      "GET /api/projects": () => (signedIn ? [makeProject({ id: 1, name: "Website" })] : out),
      "GET /api/projects/1": () => (signedIn ? makeProject({ id: 1, name: "Website" }) : out),
      "GET /api/settings": () => (signedIn ? { holidays: [] } : out),
      "GET /api/stats": () => ({}),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
      "POST /api/session": () => {
        signedIn = true;
        return { ...makeSession(), key: "a new key" };
      },
    });
    const app = (
      <SessionBoundary>
        <Routes>
          <Route path="/projects/:projectId/tasks" element={<ProjectPage />} />
        </Routes>
      </SessionBoundary>
    );
    const rendered = renderApp(app, { route: "/projects/1/tasks" });
    startLoading(rendered.client, { pathname: "/projects/1/tasks", search: "" });
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "alice" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a long password" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Website" })).toBeTruthy();
  });
});

describe("a project's list", () => {
  const open = (own: () => unknown) => {
    const calls = fakeApi({
      "GET /api/projects/7": own,
      "GET /api/projects": () => [makeProject({ id: 7, name: "Website" })],
      "GET /api/tasks": () => ({ body: [makeTask({ id: 1, title: "Plan" })], total: 1 }),
      "GET /api/stats": () => ({}),
    });
    renderApp(<ProjectPage />, {
      route: "/projects/7/tasks",
      path: "/projects/:projectId/tasks",
      data: [[keys.projects, [makeProject({ id: 7, name: "Website" })]]],
    });
    return calls;
  };

  it("shows from the list of projects, and asks for its tasks, before its own answer", () => {
    const calls = open(() => makeProject({ id: 7, name: "Website" }));
    expect(screen.getByRole("heading", { name: "Website" })).toBeTruthy();
    expect(calls.map((c) => c.path)).toEqual(expect.arrayContaining(["/api/projects/7", "/api/tasks"]));
  });

  it("is not found when its own request says so, though the list still has it", async () => {
    open(() => ({ status: 404, body: {} }));
    expect(await screen.findByRole("heading", { name: "Project not found" })).toBeTruthy();
  });
});

describe("resting on a link to a task", () => {
  it("reads the task after a moment, but not each one crossed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = fakeApi({ "GET /api/tasks/2": () => makeTask({ id: 2 }) });
    function Links() {
      usePrefetchOnHover();
      return (
        <>
          <Link to="/tasks/1">One</Link>
          <Link to="/tasks/2">Two</Link>
          <Link to="/tasks/new">New</Link>
        </>
      );
    }
    renderApp(<Links />);
    fireEvent.focusIn(screen.getByRole("link", { name: "One" }));
    await vi.advanceTimersByTimeAsync(40);
    fireEvent.pointerOver(screen.getByRole("link", { name: "Two" }));
    await vi.advanceTimersByTimeAsync(40);
    expect(calls).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(80);
    await waitFor(() => expect(calls.map((c) => c.path)).toEqual(["/api/tasks/2"]));
    fireEvent.pointerOver(screen.getByRole("link", { name: "New" }));
    await vi.advanceTimersByTimeAsync(200);
    expect(calls).toHaveLength(1);
  });
});
