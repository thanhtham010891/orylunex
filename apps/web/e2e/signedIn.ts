import { type APIRequestContext, type Page, test as base, expect } from "@playwright/test";

/** The admin e2e/setup.ts sets up, on a database made for the run. */
export const ADMIN = { name: "alice", password: "only for the end-to-end tests" };

/** Signs in through the API, as a script does: `request` keeps the cookie; returns the sign-in key. */
export async function signIn(request: APIRequestContext, { name, password } = ADMIN): Promise<string> {
  const answer = await request.post("/api/session", { data: { name, password } });
  expect(answer.status(), await answer.text()).toBe(200);
  return ((await answer.json()) as { key: string }).key;
}

/** Fills the sign-in form the page shows. */
export async function fillSignIn(page: Page, { name, password } = ADMIN) {
  const dialog = page.getByRole("dialog", { name: /^Sign in/ });
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Password").fill(password);
  await dialog.getByRole("button", { name: "Sign in" }).click();
  await expect(dialog).toBeHidden();
}

type State = Awaited<ReturnType<APIRequestContext["storageState"]>>;

/** `test` whose `page` and `request` are the admin's, signed in once for all: with one session between them. */
export const test = base.extend<object, { session: { key: string; state: State } }>({
  session: [
    async ({ playwright }, use, { project }) => {
      const baseURL = project.use.baseURL ?? "";
      const request = await playwright.request.newContext({ baseURL });
      const key = await signIn(request);
      const { cookies } = await request.storageState();
      await use({
        key,
        state: { cookies, origins: [{ origin: baseURL, localStorage: [{ name: "orylunex.key", value: key }] }] },
      });
      await request.dispose();
    },
    { scope: "worker" },
  ],
  storageState: ({ session }, use) => use(session.state),
  // The key as a header for `request` only: the page must send it by itself.
  request: async ({ playwright, baseURL, session }, use) => {
    const request = await playwright.request.newContext({
      baseURL,
      storageState: session.state,
      extraHTTPHeaders: { "X-Orylunex-Key": session.key },
    });
    await use(request);
    await request.dispose();
  },
});
