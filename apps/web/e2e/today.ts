import type { APIRequestContext, Page } from "@playwright/test";

/**
 * Fixes the browser's clock at noon of the org's date as the server sees it, and returns that date `days` on: a test
 * builds its dates from it, not from the machine's clock, so one that runs over midnight still sees one day. The org
 * of the end-to-end database keeps its default zone, UTC.
 */
export async function fixToday(page: Page, request: APIRequestContext): Promise<(days?: number) => string> {
  const { today } = (await (await request.get("/api/settings")).json()) as { today: string };
  const noon = Date.parse(`${today}T12:00:00Z`);
  await page.clock.setFixedTime(noon);
  return (days = 0) => new Date(noon + days * 86_400_000).toISOString().slice(0, 10);
}
