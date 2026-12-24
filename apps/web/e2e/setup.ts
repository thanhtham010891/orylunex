import { execFileSync } from "node:child_process";
import type { FullConfig } from "@playwright/test";
import { ADMIN } from "./signedIn";

/** Sets up the admin of each server's new database, which it serves already: no restart is needed. */
export default function setup(config: FullConfig) {
  const { databases } = config.metadata as { databases: string[] };
  for (const database of databases) {
    const command = ["run", "orylunex", "--db", database, "account", "setup", "--name", ADMIN.name, "--password-stdin"];
    execFileSync("uv", command, { cwd: "../server", input: `${ADMIN.password}\n` });
  }
}
