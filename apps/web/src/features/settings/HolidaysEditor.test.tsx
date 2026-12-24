import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { HolidaysEditor, holidaysError } from "./HolidaysEditor";
import type { OrgSettings } from "./types";

const settings = (fields: Partial<OrgSettings> = {}): OrgSettings => ({
  timezone: "Asia/Ho_Chi_Minh",
  week_start: 0,
  trash_retention_days: 30,
  working_days: [0, 1, 2, 3, 4],
  confirmed: true,
  version: 4,
  updated_at: "2026-12-01T00:00:00+00:00",
  today: "2026-12-12",
  holidays: [{ date: "2027-02-06", name: "Tết", yearly: false }],
  default_statuses: [],
  ...fields,
});

const names = () => [...screen.queryAllByLabelText(/^Name of holiday/)].map((i) => (i as HTMLInputElement).value);
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save holidays" }));

describe("holidaysError", () => {
  it("follows the API's rules", () => {
    const h = (date: string, name = "H", yearly = false) => ({ date, name, yearly });
    expect(holidaysError([h("2027-01-01"), h("2027-01-02")])).toBe("");
    expect(holidaysError([h("")])).toBe("Every holiday needs a date.");
    expect(holidaysError([h("2027-01-01", "  ")])).toBe("Every holiday needs a name.");
    expect(holidaysError([h("2027-01-01", "A"), h("2027-01-01", "B")])).toBe("A and B fall on the same day.");
    expect(holidaysError([h("2026-01-01", "A", true), h("2030-01-01", "B")])).toBe("A and B fall on the same day.");
    expect(holidaysError([h("2026-01-01", "A"), h("2030-01-01", "B")])).toBe("");
  });
});

describe("HolidaysEditor", () => {
  it("adds Vietnam's fixed holidays that are missing, as yearly", () => {
    renderApp(
      <HolidaysEditor
        settings={settings({ holidays: [{ date: "2026-04-30", name: "30/4", yearly: true }] })}
        onLatest={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Add Vietnam's fixed holidays" }));
    expect(names()).toEqual(["30/4", "New Year's Day", "International Workers' Day", "National Day"]);
    const list = screen.getByRole("list", { name: "Holiday list" });
    expect(
      within(list)
        .getAllByRole("checkbox")
        .every((c) => (c as HTMLInputElement).checked),
    ).toBe(true);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add Vietnam's fixed holidays" }).disabled).toBe(true);
  });

  it("offers them in Vietnam's time zone only", () => {
    renderApp(<HolidaysEditor settings={settings({ timezone: "Europe/Paris" })} onLatest={() => {}} />);
    expect(screen.queryByRole("button", { name: /Vietnam/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Add holiday" })).toBeTruthy();
  });

  it("saves the list with the settings' version and hands the result to the page", async () => {
    const calls = fakeApi({
      "PUT /api/settings/holidays": ({ body }) => ({ body: settings({ ...(body as { holidays: [] }), version: 5 }) }),
    });
    const onLatest = vi.fn<(latest: OrgSettings, conflict: boolean) => void>();
    renderApp(<HolidaysEditor settings={settings()} onLatest={onLatest} />);
    fireEvent.click(screen.getByRole("button", { name: "Add holiday" }));
    fireEvent.change(screen.getByLabelText("Date of holiday 2"), { target: { value: "2027-02-07" } });
    fireEvent.change(screen.getByLabelText("Name of holiday 2"), { target: { value: " Tết (2) " } });
    save();
    await waitFor(() => expect(onLatest).toHaveBeenCalled());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      version: 4,
      holidays: [
        { date: "2027-02-06", name: "Tết", yearly: false },
        { date: "2027-02-07", name: "Tết (2)", yearly: false },
      ],
    });
    expect(onLatest.mock.calls[0]![0].version).toBe(5);
    expect(onLatest.mock.calls[0]![1]).toBe(false);
  });

  it("refuses an incomplete or clashing list before sending", () => {
    const calls = fakeApi({});
    renderApp(<HolidaysEditor settings={settings()} onLatest={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Add holiday" }));
    save();
    expect(screen.getByRole("alert").textContent).toBe("Every holiday needs a date.");
    fireEvent.change(screen.getByLabelText("Date of holiday 2"), { target: { value: "2027-02-06" } });
    fireEvent.change(screen.getByLabelText("Name of holiday 2"), { target: { value: "Again" } });
    save();
    expect(screen.getByRole("alert").textContent).toBe("Tết and Again fall on the same day.");
    fireEvent.click(screen.getByRole("button", { name: "Remove Again" }));
    save();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(calls).toEqual([]); // unchanged: nothing sent
  });

  it("loads the latest holidays after a conflict", async () => {
    const latest = settings({ version: 6, holidays: [{ date: "2027-01-01", name: "New Year", yearly: true }] });
    fakeApi({
      "PUT /api/settings/holidays": () => ({
        status: 409,
        body: { detail: "changed", code: "version_conflict", current: latest },
      }),
    });
    const onLatest = vi.fn<(latest: OrgSettings, conflict: boolean) => void>();
    renderApp(<HolidaysEditor settings={settings()} onLatest={onLatest} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove Tết" }));
    save();
    await waitFor(() => expect(names()).toEqual(["New Year"]));
    expect(onLatest).toHaveBeenCalledWith(latest, true);
    expect(await screen.findByText(/changed elsewhere/)).toBeTruthy();
  });
});
