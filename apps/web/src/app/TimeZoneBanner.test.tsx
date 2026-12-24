import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSession } from "../features/account/testing";
import { useSettings } from "../features/settings";
import { makeSettings } from "../features/settings/testing";
import { keys } from "../shared/api/keys";
import { browserTimeZone } from "../shared/lib/orgDate";
import { fakeApi, renderApp } from "../shared/test/render";
import { TimeZoneBanner } from "./TimeZoneBanner";

/** Says when the settings the banner reads have come, so a test can tell "not shown" from "not loaded yet". */
function Loaded() {
  return useSettings().data ? <p>Settings loaded</p> : null;
}

// Not the zone of any test machine.
const SET = "Pacific/Chatham";

function show(confirmed = false, route = "/", access: "admin" | "member" = "admin") {
  let settings = makeSettings({ timezone: SET, confirmed, version: 4 });
  const calls = fakeApi({
    "GET /api/settings": () => ({ body: settings }),
    "PATCH /api/settings": ({ body }) => {
      settings = { ...settings, ...(body as object), confirmed: true, version: 5 };
      return { body: settings };
    },
  });
  renderApp(
    <>
      <TimeZoneBanner />
      <Loaded />
    </>,
    { route, data: [[keys.session, makeSession({ access })]] },
  );
  return calls;
}

describe("TimeZoneBanner", () => {
  it("keeps the zone set with one click, and goes", async () => {
    const calls = show();
    expect(await screen.findByRole("button", { name: `Use ${browserTimeZone()}` })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: `Keep ${SET}` }));
    await waitFor(() => expect(screen.queryByText(/^Dates follow/)).toBeNull());
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ timezone: SET, version: 4 });
  });

  it("links to the settings for another zone", async () => {
    show();
    const link = await screen.findByRole("link", { name: "Settings" });
    expect(link.getAttribute("href")).toBe("/settings");
  });

  it("uses the browser's zone with one click", async () => {
    const calls = show();
    fireEvent.click(await screen.findByRole("button", { name: `Use ${browserTimeZone()}` }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ timezone: browserTimeZone(), version: 4 }),
    );
  });

  it("shows on Home only, not on every page", async () => {
    show(false, "/tasks/3");
    await screen.findByText("Settings loaded");
    expect(screen.queryByText(/^Dates follow/)).toBeNull();
  });

  it("is not shown to a member, who may not set it", async () => {
    show(false, "/", "member");
    await screen.findByText("Settings loaded");
    expect(screen.queryByText(/^Dates follow/)).toBeNull();
  });

  it("is not shown once the settings were saved", async () => {
    show(true);
    await screen.findByText("Settings loaded");
    expect(screen.queryByText(/^Dates follow/)).toBeNull();
  });
});
