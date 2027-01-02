// Lint of the web UI.
import { readdirSync } from "node:fs";
import js from "@eslint/js";
import vitest from "@vitest/eslint-plugin";
import boundaries from "eslint-plugin-boundaries";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

// The features each feature may use (besides shared/). Pages in app/ may use every feature. Changing this is a
// design decision: say why in the commit.
const FEATURE_USES = {
  // Signing in, one's own account, and the people: every page is behind it.
  account: [],
  projects: [],
  // Settings → Agents: the page hands it the projects an agent can have a role in.
  agents: [],
  // The org settings set the statuses of new projects (with the projects' editor) and move schedules to a new zone.
  settings: ["projects", "schedules"],
  // A project's orbit names the tasks its team works on, and what each session does.
  orbit: ["tasks", "sessions"],
  // What the sessions of agents do, on the cards of their tasks and of the team.
  sessions: [],
  // Who several tasks can be given to: the agents of their project.
  tasks: ["projects", "sessions", "agents"],
  // A page is a numbered thing as a task is: its number, its tags and what its text mentions are the same.
  wiki: ["tasks"],
  dependencies: ["tasks"],
  attachments: ["tasks"],
  // Turns a recording attached to a task into text, and attaches that.
  speech: ["attachments"],
  timeline: ["tasks"],
  calendar: ["tasks"],
  history: ["tasks", "projects"],
  schedules: ["tasks", "projects"],
  // A question names tasks, and says where the code of its own is.
  questions: ["tasks", "orbit"],
  // The decisions of the agents' PMs that wait, on Waiting for you, a task's page and a project's settings. One that
  // finishes a milestone says where its code is, and which tasks led to it.
  proposals: ["orbit", "tasks", "dependencies"],
  reports: [],
  // The Activity page links an actor's last event to where the task page shows it, and says which card is yours.
  team: ["history", "account", "sessions"],
};

// A feature folder without an entry above fails here, before any file is linted.
const missing = readdirSync(new URL("src/features/", import.meta.url)).filter((name) => !(name in FEATURE_USES));
if (missing.length) {
  throw new Error(`eslint.config.js: add the features these may use to FEATURE_USES: ${missing.join(", ")}`);
}

/** `no-restricted-syntax` entries: [selector, message]. A message starts with the name ALLOWED_IN knows it by. */
const banned = (...entries) => entries.map(([selector, message]) => ({ selector, message }));

const BANNED_EVERYWHERE = [
  [
    "CallExpression[callee.name='fetch']",
    "fetch: call the API through the feature's api.ts hooks; only shared/api/http.ts calls fetch.",
  ],
  ["Property[key.name='queryKey'] > ArrayExpression", "query-keys: query keys come from shared/api/keys.ts."],
  [
    "Property[key.name='onMutate']",
    "optimistic: no optimistic updates; show the busy state, then the server's answer.",
  ],
  [
    "CallExpression[callee.name=/^use(Layout|Insertion)?Effect$/] > ArrowFunctionExpression[body.type!='BlockStatement']",
    "effects: give the effect a block body; React calls whatever it returns as its cleanup (window.scrollTo returns a Promise).",
  ],
  ["CallExpression[callee.name='createContext']", "context: no context outside shared/."],
  ["NewExpression[callee.name='Date'][arguments.length=0]", "today: today and now come from shared/lib/orgDate.ts."],
  [
    "CallExpression[callee.object.name='Date'][callee.property.name='now']",
    "today: today and now come from shared/lib/orgDate.ts.",
  ],
  ["ExportAllDeclaration", "re-exports: re-exports only in a feature's index.ts."],
  ["ExportNamedDeclaration[source]", "re-exports: re-exports only in a feature's index.ts."],
  ["ExportDefaultDeclaration", "exports: named exports only."],
  ["MemberExpression[property.name='message']", "errors: show errors with describeError from shared/api/errors.ts."],
];
// A later entry replaces an earlier one for the files both match, so a file under shared/ repeats what shared/ may do.
const SHARED = ["context", "errors"];
const ALLOWED_IN = {
  "src/shared/**": SHARED,
  "src/shared/api/http.ts": [...SHARED, "fetch"],
  "src/shared/api/keys.ts": [...SHARED, "query-keys"],
  "src/shared/lib/**": [...SHARED, "today"],
  "src/features/*/index.ts": ["re-exports"],
};
const restrictions = (allowed = []) =>
  banned(...BANNED_EVERYWHERE.filter(([, message]) => !allowed.some((rule) => message.startsWith(`${rule}:`))));

export default tseslint.config(
  { ignores: ["node_modules/", "coverage/", "test-results/", "playwright-report/"] },

  // Base and type-checked rules.
  js.configs.recommended,
  ...tseslint.configs.recommendedTypeChecked,
  {
    files: ["src/**/*.{ts,tsx}", "e2e/**/*.ts", "playwright.config.ts"],
    languageOptions: { parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname } },
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/ban-ts-comment": ["error", { "ts-expect-error": "allow-with-description" }],
      "@typescript-eslint/switch-exhaustiveness-check": [
        "error",
        { considerDefaultExhaustiveForUnions: false, requireDefaultForNonUnion: false },
      ],
      // An error in app code; in tests a wrong `!` fails the test anyway, so it stays a warning there.
      "@typescript-eslint/no-non-null-assertion": "error",
      // As tsc's noUnusedLocals: a property taken out to drop it from `...rest` is not unused.
      "@typescript-eslint/no-unused-vars": ["error", { ignoreRestSiblings: true }],
    },
  },
  { files: ["vite.config.ts", "eslint.config.js"], ...tseslint.configs.disableTypeChecked },
  { files: ["eslint.config.js"], languageOptions: { globals: { URL: "readonly" } } },

  // Hooks and accessibility.
  {
    files: ["src/**/*.tsx", "src/**/*.ts"],
    plugins: { "react-hooks": reactHooks },
    rules: { "react-hooks/rules-of-hooks": "error", "react-hooks/exhaustive-deps": "error" },
  },
  { files: ["src/**/*.tsx"], ...jsxA11y.flatConfigs.recommended },
  // A log scrolls in a box of its own, so the keyboard has to reach it.
  {
    files: ["src/**/*.tsx"],
    rules: { "jsx-a11y/no-noninteractive-tabindex": ["error", { roles: ["tabpanel", "log"], tags: [] }] },
  },
  // Off for the whole UI: a dialog or a form that was asked for puts the cursor in its first field.
  { files: ["src/**/*.tsx"], rules: { "jsx-a11y/no-autofocus": "off" } },

  // Syntax bans, with the folders each one exempts.
  { files: ["src/**/*.{ts,tsx}"], rules: { "no-restricted-syntax": ["error", ...restrictions()] } },
  ...Object.entries(ALLOWED_IN).map(([pattern, allowed]) => ({
    files: [pattern],
    rules: { "no-restricted-syntax": ["error", ...restrictions(allowed)] },
  })),

  // Size.
  {
    files: ["src/**/*.tsx"],
    ignores: ["src/**/*.test.tsx", "src/app/pages/**"],
    rules: { "max-lines": ["error", { max: 250, skipBlankLines: true, skipComments: true }] },
  },
  {
    files: ["src/app/pages/*.tsx"],
    ignores: ["src/**/*.test.tsx"],
    rules: { "max-lines": ["error", { max: 120, skipBlankLines: true, skipComments: true }] },
  },

  // One way to save a versioned object: forms go through useVersionedForm, which owns the conflict dialog.
  // The dialog's row type and preview() stay importable, for the diff functions of the features.
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/shared/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["**/shared/ui/ConflictDialog"],
              importNames: ["ConflictDialog"],
              message: "Save versioned objects with useVersionedForm (shared/ui), which shows the conflict dialog.",
            },
          ],
        },
      ],
    },
  },

  // Tests.
  {
    files: ["src/**/*.test.{ts,tsx}"],
    plugins: { vitest },
    rules: {
      "vitest/no-disabled-tests": "error",
      "vitest/no-focused-tests": "error",
      "@typescript-eslint/no-non-null-assertion": "warn",
    },
  },

  // Layers.
  {
    files: ["src/**/*.{ts,tsx}"],
    plugins: { boundaries },
    settings: {
      "import/resolver": { node: { extensions: [".ts", ".tsx"] } },
      "boundaries/elements": [
        { type: "shared", pattern: "src/shared", partialMatch: false },
        { type: "feature", pattern: "src/features/*", capture: ["name"], partialMatch: false },
        { type: "app", pattern: "src/app", partialMatch: false },
      ],
      "boundaries/files": [
        { pattern: "src/features/*/index.ts", category: "public" },
        { pattern: "src/features/*/testing.ts", category: "testing" },
        { pattern: "src/**/*.test.{ts,tsx}", category: "test" },
      ],
    },
    rules: {
      "boundaries/no-unknown-files": "error",
      "boundaries/dependencies": [
        "error",
        {
          default: "disallow",
          message: "This import breaks the layers of the web UI: see FEATURE_USES in eslint.config.js.",
          policies: [
            { from: { element: { types: ["feature", "app"] } }, allow: { to: { element: { type: "shared" } } } },
            // Pages use every feature, through its index.ts.
            {
              from: { element: { type: "app" } },
              allow: { to: { element: { type: "feature" }, file: { categories: "public" } } },
            },
            // A feature uses the features listed for it, through their index.ts.
            ...Object.entries(FEATURE_USES)
              .filter(([, uses]) => uses.length)
              .map(([name, uses]) => ({
                from: { element: { type: "feature", captured: { name } } },
                allow: uses.map((used) => ({
                  to: { element: { type: "feature", captured: { name: used } }, file: { categories: "public" } },
                })),
              })),
            // Tests may also use the fixtures of any feature.
            {
              from: { file: { categories: "test" } },
              allow: { to: { element: { type: "feature" }, file: { categories: "testing" } } },
            },
          ],
        },
      ],
    },
  },
);
