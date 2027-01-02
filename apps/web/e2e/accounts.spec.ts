import { type Browser, expect, type Page } from "@playwright/test";
import { ADMIN, fillSignIn, signIn, test } from "./signedIn";

const PHRASE = "a phrase of the new member";

/** A browser of its own, signed out. */
const visitor = async (browser: Browser) =>
  (await browser.newContext({ storageState: { cookies: [], origins: [] } })).newPage();

/** Ends the session of a page behind its back, as its end after 14 days does. */
const endSession = (page: Page) => page.context().clearCookies();

/** Sends the new task without a session. A request in the background can find its end first: the form to sign in is then
 * over the button already, where a click of the mouse would wait for ever. */
const sendForm = (page: Page) => page.getByRole("button", { name: "Create task" }).dispatchEvent("click");

/** Whether the page needs no scrolling sideways. */
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

/** A new member, who joined by an invite link of the admin; the page they joined on. */
async function member(page: Page, browser: Browser, name: string) {
  await page.goto("/settings/people");
  await page.getByRole("button", { name: "Invite" }).click();
  const made = page.getByRole("dialog", { name: "Invite link" });
  const link = await made.getByLabel("Link").inputValue();
  await made.getByRole("button", { name: "Done" }).click();
  const theirs = await visitor(browser);
  await theirs.goto(link);
  await expect(theirs).toHaveURL(/\/join$/); // the secret has left the address bar
  await theirs.getByLabel("Name").fill(name);
  await theirs.getByLabel("New password").fill(PHRASE);
  await theirs.getByLabel("The same password again").fill(PHRASE);
  await theirs.getByRole("button", { name: "Join" }).click();
  await expect(theirs.getByRole("link", { name: "Add task" })).toBeVisible();
  return { theirs, link };
}

test("a form keeps what was typed when its person signs in again, and is empty for another", async ({
  page,
  browser,
}) => {
  const name = `mai${Date.now() % 100_000}`;
  await member(page, browser, name);
  // Sessions of this page alone: the other tests go on with theirs.
  const mine = await visitor(browser);
  await mine.goto("/tasks/new");
  await fillSignIn(mine);
  const title = mine.getByLabel(/^Title/);
  await title.fill("Half a thought");

  await endSession(mine);
  await sendForm(mine);
  const overlay = mine.getByRole("dialog", { name: "Sign in again" });
  await expect(overlay).toContainText("Your session has ended.");
  await expect(overlay.getByLabel("Name")).toHaveValue(ADMIN.name);
  await mine.keyboard.press("Escape");
  await mine.keyboard.press("Escape");
  await expect(overlay).toBeVisible();
  await fillSignIn(mine);
  await expect(title).toHaveValue("Half a thought");

  await endSession(mine);
  await sendForm(mine);
  await fillSignIn(mine, { name, password: PHRASE });
  await expect(title).toHaveValue("");
  await mine.goto("/settings/account");
  await expect(mine.getByRole("heading", { name })).toBeVisible();
});

test("an invite link makes one member, who does everything but what an admin alone decides", async ({
  page,
  browser,
}) => {
  const name = `bob${Date.now() % 100_000}`;
  const { theirs, link } = await member(page, browser, name);

  // Used once, the link says so as soon as it is opened, before anything is typed.
  const late = await visitor(browser);
  await late.goto(link);
  await expect(late.getByRole("alert")).toHaveText("This link no longer works: ask for a new one.");
  await expect(late.getByLabel("Name")).toHaveCount(0);

  await theirs.goto("/settings");
  const tabs = theirs.getByRole("navigation", { name: "Settings" });
  await expect(tabs.getByRole("link")).toHaveText(["General", "Account"]);
  await theirs.goto("/settings/agents");
  await expect(theirs.getByText("Only an admin can do this.")).toBeVisible();
  await expect(theirs.getByRole("button", { name: "Add agent" })).toHaveCount(0);

  await theirs.goto("/tasks/new");
  await theirs.getByLabel(/^Title/).fill(`Theirs ${name}`);
  await theirs.getByRole("button", { name: "Create task" }).click();
  await expect(theirs.getByRole("heading", { name: `Theirs ${name}` })).toBeVisible();
  await page.goto("/activity");
  await page.getByRole("button", { name: "Everybody" }).click();
  await expect(page.getByRole("heading", { name: `${name} person` })).toBeVisible();
  await expect(page.getByRole("heading", { name: `${ADMIN.name} you` })).toBeVisible();

  // Disabled, they are out at the next request.
  await page.goto("/settings/people");
  const row = page.getByRole("listitem").filter({ hasText: name });
  await row.locator("summary").click();
  await row.getByRole("button", { name: "Disable" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Disable" }).click();
  await expect(row.getByText("Disabled")).toBeVisible();
  await theirs.reload();
  await expect(theirs.getByRole("dialog", { name: "Sign in" })).toBeVisible();
});

test("a member reads the settings, restores from the trash and pauses agents, and is offered nothing more there", async ({
  page,
  browser,
  request,
}) => {
  const name = `kim${Date.now() % 100_000}`;
  const { theirs } = await member(page, browser, name);

  await theirs.goto("/settings");
  await expect(theirs.getByText("Only an admin changes these settings.")).toBeVisible();
  await expect(theirs.getByRole("button", { name: /^Save/ })).toHaveCount(0);
  const old = (await (await request.post("/api/tasks", { data: { title: `Old ${name}` } })).json()) as {
    id: number;
  };
  await theirs.goto(`/tasks/${old.id}`);
  await theirs.getByRole("button", { name: "Delete" }).click();
  await theirs.getByRole("dialog").getByRole("button", { name: "Move to trash" }).click();
  await expect(theirs.getByText(`"Old ${name}" moved to trash`)).toBeVisible();
  await theirs.goto("/trash");
  const trashed = theirs.getByRole("listitem").filter({ hasText: `Old ${name}` });
  await expect(trashed.getByRole("button", { name: /^Restore/ })).toBeVisible();
  await expect(theirs.getByRole("button", { name: /forever$/ })).toHaveCount(0);
  await expect(theirs.getByRole("button", { name: "Empty trash" })).toHaveCount(0);
  await theirs.setViewportSize({ width: 390, height: 800 });
  expect(await fits(theirs)).toBe(true);
  await trashed.getByRole("button", { name: /^Restore/ }).click();
  await expect(trashed).toHaveCount(0);
  const project = (await (await request.post("/api/projects", { data: { name: `P ${name}` } })).json()) as {
    id: number;
  };
  await theirs.goto(`/projects/${project.id}/edit`);
  await theirs.getByRole("button", { name: "Pause agents" }).click();
  await expect(theirs.getByRole("button", { name: "Resume agents" })).toBeVisible();
  await expect(theirs.getByRole("button", { name: "Delete", exact: true })).toHaveCount(0);
  for (const path of ["/settings", `/projects/${project.id}/edit`]) {
    await theirs.goto(path);
    await expect(theirs.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await fits(theirs)).toBe(true);
  }
});

test("signing out leaves nothing to go back to", async ({ browser, playwright, baseURL }) => {
  const page = await visitor(browser);
  await page.goto("/");
  await fillSignIn(page);
  await page.goto("/settings/account");
  const cookies = await page.context().cookies();
  const key = await page.evaluate(() => localStorage.getItem("orylunex.key"));
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("dialog", { name: "Sign in" })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("orylunex.key"))).toBeNull();
  expect(await page.context().cookies()).toEqual([]);
  const replay = await playwright.request.newContext({
    baseURL,
    storageState: { cookies, origins: [] },
    extraHTTPHeaders: { "X-Orylunex-Key": key ?? "" },
  });
  expect((await replay.get("/api/session")).status()).toBe(401);
  await replay.dispose();
});

test("the sign-in form and the join page fit a small phone, and the focus stays in the form", async ({
  browser,
  request,
}) => {
  const page = await visitor(browser);
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/");
  const dialog = page.getByRole("dialog", { name: "Sign in" });
  await expect(dialog.getByLabel("Name")).toBeFocused();
  await expect(dialog.getByLabel("Name")).toHaveAttribute("autocomplete", "username");
  await expect(dialog.getByLabel("Password")).toHaveAttribute("autocomplete", "current-password");
  expect(await fits(page)).toBe(true);
  const invite = (await (await request.post("/api/people/links", { data: { kind: "invite" } })).json()) as {
    url_path: string;
  };
  await page.goto(invite.url_path);
  await expect(page.getByLabel("New password")).toHaveAttribute("autocomplete", "new-password");
  expect(await fits(page)).toBe(true);
  // A link that is gone says so, on a phone too: opened as a link is, on a page of its own.
  const gone = await visitor(browser);
  await gone.setViewportSize({ width: 320, height: 640 });
  await gone.goto("/join#invite-none");
  await expect(gone.getByRole("alert")).toHaveText("This link no longer works: ask for a new one.");
  expect(await fits(gone)).toBe(true);
});

test("an image attached to a task shows, and any file is saved under its name", async ({ page, request }) => {
  const { id } = (await (await request.post("/api/tasks", { data: { title: `Files ${Date.now()}` } })).json()) as {
    id: number;
  };
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "base64",
  );
  const files = [
    { name: "dot.png", mimeType: "image/png", buffer: png },
    { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") },
  ];
  for (const file of files) {
    const sent = await request.post(`/api/tasks/${id}/attachments`, {
      multipart: { file },
      headers: { "X-Requested-With": "e2e" },
    });
    expect(sent.status()).toBe(201);
  }
  await page.goto(`/tasks/${id}#attachments`);
  const image = page.getByRole("listitem").filter({ hasText: "dot.png" }).locator("img");
  await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1);
  const saving = page.waitForEvent("download");
  await page.getByRole("button", { name: 'Download "notes.txt"' }).click();
  expect((await saving).suggestedFilename()).toBe("notes.txt");
});

/** A second of silence. */
function wav(): Buffer {
  const rate = 8000;
  const head = Buffer.alloc(44);
  head.write("RIFF", 0);
  head.writeUInt32LE(36 + rate, 4);
  head.write("WAVEfmt ", 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20); // plain samples
  head.writeUInt16LE(1, 22); // one channel
  head.writeUInt32LE(rate, 24);
  head.writeUInt32LE(rate, 28);
  head.writeUInt16LE(1, 32);
  head.writeUInt16LE(8, 34); // bits a sample
  head.write("data", 36);
  head.writeUInt32LE(rate, 40);
  return Buffer.concat([head, Buffer.alloc(rate, 128)]);
}

test("a recording attached to a task is played on its page", async ({ page, request }) => {
  const { id } = (await (await request.post("/api/tasks", { data: { title: `Talk ${Date.now()}` } })).json()) as {
    id: number;
  };
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/tasks/${id}#attachments`);
  await page
    .getByLabel("Choose files to attach")
    .setInputFiles({ name: "talk.wav", mimeType: "audio/wav", buffer: wav() });
  const opening = page.waitForEvent("popup");
  await page.getByRole("link", { name: "talk.wav" }).click();
  const file = await opening;
  await file.setViewportSize({ width: 390, height: 844 });
  const player = file.getByLabel("talk.wav");
  await expect.poll(() => player.evaluate((sound: HTMLAudioElement) => sound.duration)).toBe(1);
  await player.evaluate((sound: HTMLAudioElement) => sound.play());
  await expect.poll(() => player.evaluate((sound: HTMLAudioElement) => sound.ended)).toBe(true);
  expect(await fits(file)).toBe(true);
});

test("a file is read in a tab of its own, and one added to a comment or the description shows there", async ({
  page,
  request,
}) => {
  const { id } = (await (
    await request.post("/api/tasks", {
      data: { title: `Read the plan of the whole relaunch before spring ${Date.now()}` },
    })
  ).json()) as {
    id: number;
  };
  const plan = "# The plan\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- [ ] first";
  await request.post(`/api/tasks/${id}/attachments`, {
    multipart: { file: { name: "plan.md", mimeType: "text/markdown", buffer: Buffer.from(plan) } },
    headers: { "X-Requested-With": "e2e" },
  });
  await page.goto(`/tasks/${id}`);
  const box = page.getByRole("combobox", { name: "Comment" });
  await box.fill("Read ");
  await page.getByLabel("Attach a file").click();
  await page.getByRole("button", { name: "plan.md", exact: true }).click();
  await expect(box).toHaveValue(/^Read \[plan\.md\]\(attachment:\d+\) $/);
  // A screenshot pasted at the caret.
  await box.evaluate(async (el) => {
    const canvas = Object.assign(document.createElement("canvas"), { width: 300, height: 100 });
    const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done));
    const data = new DataTransfer();
    data.items.add(new File([blob ?? ""], "image.png", { type: "image/png" }));
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await expect(box).toHaveValue(/!\[image\.png\]\(attachment:\d+\) $/);
  await page.getByRole("button", { name: "Comment", exact: true }).click();
  const comments = page.getByRole("region", { name: "History" });
  const image = comments.getByRole("img", { name: "image.png" });
  await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(300);
  // Dragged from the top of the page to the description being written, a file keeps its editor open.
  await page.getByRole("button", { name: "Edit description" }).click();
  const description = page.getByRole("combobox", { name: "Description" });
  await description.fill("Notes:");
  const dragged = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["all of it"], "notes.txt", { type: "text/plain" }));
    return data;
  });
  await page.getByRole("heading", { level: 1 }).dispatchEvent("dragover", { dataTransfer: dragged });
  await description.dispatchEvent("dragover", { dataTransfer: dragged });
  await description.dispatchEvent("drop", { dataTransfer: dragged });
  await expect(description).toHaveValue(/^Notes: \[notes\.txt\]\(attachment:\d+\) $/);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("tabpanel").getByRole("link", { name: "notes.txt" })).toBeVisible();
  await page.goto(`/tasks/${id}/edit`);
  await expect(page.getByLabel("Attach a file")).toBeVisible();
  await page.goto(`/tasks/${id}`);
  const opening = page.waitForEvent("popup");
  await comments.getByRole("link", { name: "plan.md" }).click();
  const file = await opening;
  await expect(file).toHaveURL(new RegExp(`/tasks/${id}/files/\\d+$`));
  await expect(file.getByRole("heading", { name: "The plan" })).toBeVisible();
  await file.reload();
  await file.getByRole("button", { name: "View source" }).click();
  await expect(file.getByText("| 1 | 2 |")).toBeVisible();
  // The activity of the team opens the files it names too: the one attached, and the one of the comment.
  const team = await page.context().newPage();
  await team.goto("/activity");
  const activity = team.getByRole("region", { name: "Activity" });
  await activity
    .getByText(/^\d more, /)
    .first()
    .click();
  await expect(activity.getByRole("link", { name: "plan.md" })).toHaveCount(2);
  // At a phone's width nothing is wider than the screen.
  for (const shown of [file, page, team]) {
    await shown.setViewportSize({ width: 390, height: 800 });
    expect(await fits(shown)).toBe(true);
  }
});

test("the API signs in as the web UI does", async ({ playwright, baseURL }) => {
  // Signed out: signing in with the cookie of a session ends that session.
  const request = await playwright.request.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  expect((await request.get("/api/tasks")).status()).toBe(401);
  const key = await signIn(request);
  expect((await request.get("/api/tasks")).status()).toBe(401);
  expect((await request.get("/api/tasks", { headers: { "X-Orylunex-Key": key } })).status()).toBe(200);
  await request.dispose();
});

test("two orgs on two ports of one host keep their sessions apart in one browser", async ({ browser }) => {
  const { other } = test.info().config.metadata as { other: string };
  const page = await visitor(browser);
  const signedIn = () => expect(page.getByRole("link", { name: "Add task" })).toBeVisible();
  await page.goto("/");
  await fillSignIn(page);
  await signedIn();
  // The cookies of one host reach every port of it: each org's has a name of its own.
  await page.goto(`${other}/`);
  await fillSignIn(page);
  await signedIn();
  await page.goto("/");
  await signedIn();
  await expect(page.getByRole("dialog", { name: /^Sign in/ })).toBeHidden();
  const names = (await page.context().cookies()).map((c) => c.name);
  expect(new Set(names).size).toBe(2);
});
