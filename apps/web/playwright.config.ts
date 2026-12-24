import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

// The end-to-end smoke test: `pnpm run e2e` builds the web UI, starts the
// server on a new, empty database in the system's temp folder (never data/orylunex.db), and drives Chromium.
const PORT = 8124;
const folder = mkdtempSync(join(tmpdir(), "orylunex-e2e-"));
const database = join(folder, "e2e.db");
// A second org on another port of the same host: the browser must keep the sessions of both (e2e/accounts.spec.ts).
const OTHER_PORT = 8125;
const otherDatabase = join(folder, "other.db");

/** A server on a new, empty database; one already on the port could be one with real data: never reused. */
const server = (db: string, port: number) => ({
  command: `uv run orylunex --db "${db}" serve --port ${port}`,
  cwd: "../server",
  url: `http://127.0.0.1:${port}/`,
  reuseExistingServer: false,
  env: { ORYLUNEX_SCHEDULER_INTERVAL: "0" },
  timeout: 60_000,
});

export default defineConfig({
  testDir: "e2e",
  // After the server started: sets up its admin (e2e/setup.ts); the tests sign in as them (e2e/signedIn.ts).
  globalSetup: "./e2e/setup.ts",
  metadata: { databases: [database, otherDatabase], other: `http://127.0.0.1:${OTHER_PORT}` },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [server(database, PORT), server(otherDatabase, OTHER_PORT)],
});
