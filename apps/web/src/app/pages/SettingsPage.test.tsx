import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSession } from "../../features/account/testing";
import type { OrgSettings } from "../../features/settings";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SettingsPage } from "./SettingsPage";

const DEFAULTS: OrgSettings["default_statuses"] = [
  { name: "To do", color: "slate", category: "open", position: 0 },
  { name: "In progress", color: "blue", category: "in_progress", position: 0 },
  { name: "On hold", color: "amber", category: "pending", position: 0 },
  { name: "Done", color: "green", category: "done", position: 0 },
];

function server() {
  let state: OrgSettings = {
    timezone: "Asia/Ho_Chi_Minh",
    week_start: 0,
    trash_retention_days: 30,
    working_days: [0, 1, 2, 3, 4],
    confirmed: true,
    version: 3,
    updated_at: "2026-12-01T00:00:00+00:00",
    today: "2026-12-12",
    holidays: [],
    default_statuses: DEFAULTS,
  };
  /** Like the API: an outdated version is a 409 with the current settings; a change bumps the version. */
  const put = (version: number, change: Partial<OrgSettings>) => {
    if (version !== state.version)
      return { status: 409, body: { detail: "changed", code: "version_conflict", current: state } };
    state = { ...state, ...change, version: state.version + 1 };
    return { body: state };
  };
  const calls = fakeApi({
    "GET /api/settings": () => ({ body: state }),
    "GET /api/schedules": () => ({ body: [], total: 0 }),
    "GET /api/backups": () => ({
      body: { kept: 7, folder: "/data/backups", latest: "2026-12-12", missing_files: 0, problem: null },
    }),
    "PUT /api/settings/default-statuses": ({ body }) => {
      const b = body as { version: number; statuses: { name: string; color: string; category: string }[] };
      const position: Record<string, number> = {};
      const statuses = b.statuses.map((s) => ({
        ...s,
        position: (position[s.category] = (position[s.category] ?? -1) + 1),
      }));
      return put(b.version, { default_statuses: statuses as OrgSettings["default_statuses"] });
    },
    "PATCH /api/settings": ({ body }) => {
      const { version, trash_retention_days } = body as { version: number; trash_retention_days?: number };
      return put(version, trash_retention_days ? { trash_retention_days } : {});
    },
    "PUT /api/settings/holidays": ({ body }) => {
      const b = body as { version: number; holidays: OrgSettings["holidays"] };
      return put(b.version, { holidays: b.holidays });
    },
  });
  return {
    calls,
    state: () => state,
    /** Someone else saves holidays. */
    setHolidays: (holidays: OrgSettings["holidays"]) => {
      state = { ...state, holidays };
    },
  };
}

const statusesSection = () => screen.getByRole("region", { name: "Statuses of new projects" });

describe("SettingsPage: hints", () => {
  it("shows an admin how the backups go", async () => {
    server();
    renderApp(<SettingsPage />);
    expect(await screen.findByText(/kept in/)).toBeTruthy();
  });

  it("says at once what today is in the zone and what a shorter retention does: read before changing", async () => {
    server();
    renderApp(<SettingsPage />);
    expect(await screen.findByText(/Today there:/)).toBeTruthy();
    expect(screen.getByText(/A shorter time removes older items from the trash at once/)).toBeTruthy();
  });

  it("each status category is named by its name alone, and adds a status from its +", async () => {
    server();
    renderApp(<SettingsPage />);
    const open = await within(await screen.findByRole("region", { name: "Statuses of new projects" })).findByRole(
      "group",
      { name: "Open" },
    );
    expect(within(open).getByRole("button", { name: "Add a status to Open" })).toBeTruthy();
  });
});

it("SettingsPage saves the time zone that was found by typing", async () => {
  const api = server();
  renderApp(<SettingsPage />, { data: [[keys.settings, api.state()]] });
  const zone = screen.getByRole("combobox", { name: "Time zone" });
  fireEvent.change(zone, { target: { value: "paris" } });
  fireEvent.keyDown(zone, { key: "Enter" });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(api.calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ timezone: "Europe/Paris", version: 3 }),
  );
});

describe("SettingsPage: statuses of new projects", () => {
  it("saves the list with the settings' version, then the holidays with the next one", async () => {
    const api = server();
    renderApp(<SettingsPage />, { data: [[keys.settings, api.state()]] });
    const section = statusesSection();
    fireEvent.change(within(section).getByLabelText("Name of status 1 in Open"), { target: { value: "Backlog" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save statuses" }));
    await waitFor(() => expect(api.state().version).toBe(4));
    expect(api.calls.find((c) => c.method === "PUT")?.body).toEqual({
      version: 3,
      statuses: [
        { name: "Backlog", color: "slate", category: "open" },
        { name: "In progress", color: "blue", category: "in_progress" },
        { name: "On hold", color: "amber", category: "pending" },
        { name: "Done", color: "green", category: "done" },
      ],
    });
    // No task uses these statuses: nothing to confirm, no usage asked.
    expect(api.calls.some((c) => c.path.includes("usage"))).toBe(false);
    await waitFor(() =>
      expect(within(statusesSection()).getByLabelText<HTMLInputElement>("Name of status 1 in Open").value).toBe(
        "Backlog",
      ),
    );

    // The holidays, saved next on the same page, use the bumped version: no conflict.
    fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }));
    fireEvent.click(screen.getByRole("button", { name: "Save holidays" }));
    await waitFor(() => expect(api.state().version).toBe(5));
    expect(api.state().holidays).toHaveLength(4);
  });

  it("loads the latest list after a conflict", async () => {
    const api = server();
    // The page was loaded at version 2; the server is at 3 with other statuses.
    renderApp(<SettingsPage />, { data: [[keys.settings, { ...api.state(), version: 2 }]] });
    fireEvent.change(within(statusesSection()).getByLabelText("Name of status 1 in Open"), {
      target: { value: "Mine" },
    });
    fireEvent.click(within(statusesSection()).getByRole("button", { name: "Save statuses" }));
    expect(await screen.findByText(/changed elsewhere/)).toBeTruthy();
    expect(api.state().version).toBe(3);
    expect(within(statusesSection()).getByLabelText<HTMLInputElement>("Name of status 1 in Open").value).toBe("To do");
  });
});

describe("SettingsPage: holidays after a conflict of the settings", () => {
  const THEIRS = [{ date: "2027-02-10", name: "Tết", yearly: false }];
  /** The page was loaded at version 2 with no holidays; meanwhile someone saved one (version 3). */
  function conflictOfTheSettings() {
    const api = server();
    api.setHolidays(THEIRS);
    renderApp(<SettingsPage />, { data: [[keys.settings, { ...api.state(), version: 2, holidays: [] }]] });
    fireEvent.change(screen.getByLabelText("Keep deleted items for"), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    return api;
  }

  it("shows their holidays, so that saving the list keeps them", async () => {
    const api = conflictOfTheSettings();
    expect(await screen.findByDisplayValue("Tết")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }));
    fireEvent.click(screen.getByRole("button", { name: "Save holidays" }));
    await waitFor(() => expect(api.state().version).toBe(4));
    expect(api.state().holidays.map((h) => h.name)).toContain("Tết");
  });

  it("never saves holidays edited before it over theirs: loads them and says so", async () => {
    const api = server();
    api.setHolidays(THEIRS);
    renderApp(<SettingsPage />, { data: [[keys.settings, { ...api.state(), version: 2, holidays: [] }]] });
    fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }));
    fireEvent.change(screen.getByLabelText("Keep deleted items for"), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText(/changed elsewhere/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save holidays" }));
    expect(await screen.findByDisplayValue("Tết")).toBeTruthy();
    expect(api.calls.some((c) => c.path === "/api/settings/holidays")).toBe(false);
    expect(api.state().holidays).toEqual(THEIRS);
  });
});

describe("SettingsPage: unsaved changes", () => {
  const open = () =>
    renderApp(
      <>
        <a href="/trash">Trash</a>
        <SettingsPage />
      </>,
      { route: "/settings", data: [[keys.settings, server().state()]] },
    );
  const asks = () => {
    fireEvent.click(screen.getByRole("link", { name: "Trash" }));
    return screen.queryAllByRole("button", { name: "Keep editing" }).length;
  };

  it("asks before holidays are lost, and no more once they are saved", async () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }));
    expect(asks()).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    fireEvent.click(screen.getByRole("button", { name: "Save holidays" }));
    expect(await screen.findByText("Holidays saved")).toBeTruthy();
    expect(asks()).toBe(0);
  });

  it("asks once before the statuses of new projects and the settings are lost", () => {
    open();
    fireEvent.change(within(statusesSection()).getByLabelText("Name of status 1 in Open"), {
      target: { value: "Mine" },
    });
    fireEvent.change(screen.getByLabelText("Keep deleted items for"), { target: { value: "40" } });
    expect(asks()).toBe(1);
  });
});

describe("SettingsPage: who may change them", () => {
  const session = (access: "admin" | "member") => [keys.session, makeSession({ access })] as const;

  it("shows a member every setting, to read only", async () => {
    const api = server();
    api.setHolidays([
      { date: "2027-02-10", name: "Tết", yearly: false },
      { date: "2026-09-02", name: "National Day", yearly: true },
    ]);
    renderApp(<SettingsPage />, { data: [[...session("member")]] });
    expect(await screen.findByText("Only an admin changes these settings.")).toBeTruthy();
    const read = Object.fromEntries(
      screen.getAllByRole("term").map((term) => [term.textContent, term.nextElementSibling?.textContent]),
    );
    expect(Object.keys(read)).toEqual([
      "Time zone",
      "First day of the week",
      "Working days",
      "Keep deleted items for",
      "Holidays",
      "Statuses of new projects",
    ]);
    expect(read["Time zone"]).toMatch(/^Asia\/Ho_Chi_MinhToday there: .*\d/);
    expect(read["First day of the week"]).toBe("Monday");
    expect(read["Working days"]).toBe("Mon, Tue, Wed, Thu, Fri");
    expect(read["Keep deleted items for"]).toBe("30 days");
    expect(read["Holidays"]).toMatch(/^Tết · .*2027.*National Day · .*, every year$/);
    expect(read["Holidays"]).not.toContain("2026");
    expect(read["Statuses of new projects"]).toBe("To doIn progressOn holdDone");
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("gives an admin the form", async () => {
    server();
    renderApp(<SettingsPage />, { data: [[...session("admin")]] });
    expect(await screen.findByRole("button", { name: "Save settings" })).toBeTruthy();
    expect(screen.queryByText("Only an admin changes these settings.")).toBeNull();
  });

  it("shows a member a week from Sunday, no holidays, and a holiday of 29 February", async () => {
    const settings = { ...server().state(), week_start: 6, working_days: [0, 1, 6] };
    const read = (name: string) => screen.getByText(name, { selector: "dt" }).nextElementSibling?.textContent;
    const { client } = renderApp(<SettingsPage />, { data: [[...session("member")], [keys.settings, settings]] });
    expect(await screen.findByText("Only an admin changes these settings.")).toBeTruthy();
    expect(read("First day of the week")).toBe("Sunday");
    expect(read("Working days")).toBe("Sun, Mon, Tue");
    expect(read("Holidays")).toBe("None");
    const leap = [{ date: "2028-02-29", name: "Leap day", yearly: true }];
    act(() => void client.setQueryData(keys.settings, { ...settings, holidays: leap }));
    expect(await screen.findByText("Leap day")).toBeTruthy();
    expect(read("Holidays")).toMatch(/^Leap day · .*29.*, every year$/);
  });

  // Each of the three forms gives way to the summary, and an error written in it would go with it.
  it.each([
    ["settings", () => fireEvent.change(screen.getByLabelText("Keep deleted items for"), { target: { value: "40" } })],
    ["holidays", () => fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }))],
    [
      "statuses",
      () => fireEvent.change(screen.getByLabelText("Name of status 1 in Open"), { target: { value: "Backlog" } }),
    ],
  ])("tells an admin made a member meanwhile who saves the %s, and gives way to the summary", async (what, edit) => {
    const settings = server().state();
    const refused = () => ({ status: 403, body: { detail: "Only an admin can do this.", code: "admin_only" } });
    fakeApi({
      "GET /api/session": () => makeSession({ access: "member" }),
      "GET /api/settings": () => settings,
      "GET /api/schedules": () => ({ body: [], total: 0 }),
      "PATCH /api/settings": refused,
      "PUT /api/settings/holidays": refused,
      "PUT /api/settings/default-statuses": refused,
    });
    renderApp(<SettingsPage />, { data: [[...session("admin")], [keys.settings, settings]] });
    edit();
    fireEvent.click(screen.getByRole("button", { name: `Save ${what}` }));
    expect(await screen.findByText("Only an admin changes these settings.")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Only an admin can do this.");
  });
});
