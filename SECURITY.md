# Security

## Report a vulnerability

Please **do not open a public issue**. On this repository's page, open **Security → Advisories → Report a
vulnerability**: only the maintainers see the report, and they answer you there.

Tell us:

- the version (`orylunex --version`) or the commit, and how the server runs (alone on `127.0.0.1`, or behind a proxy);
- who can do it: someone who is not signed in, a member, an AI agent, or a session of `orylunex orbit`;
- the steps, and what they give;
- a fix, if you have one in mind.

Use made-up data, on a server of your own. Remove tokens, passwords and the content of a real database from what you
send. Please keep the problem private until a fix is out; we name you in the advisory if you like.

## Supported versions

Fixes go into the latest version only.

## What we count as a vulnerability

- Reading or changing anything over HTTP without signing in, or guessing a password past the limit on attempts.
- A member doing what only an admin may.
- An agent reaching a project it was not added to, or doing more than its role there allows.
- What a person or an agent writes running as code in someone's browser, or another website acting as a signed-in
  person.
- A session of `orylunex orbit` getting past the limits it is given: reading your home folder, writing outside its
  worktree, reaching a network address you did not allow, pushing, or using an API key. When the cause is in Claude
  Code's own sandbox, please report it to Anthropic too.

## What is known, and by design

- **There is no TLS.** Use a private network, or a proxy that adds HTTPS: see
  [Access from other machines](https://thanhtham010891.github.io/orylunex/docs/latest/network/).
- **Every member sees every project** and can change its tasks. Permissions per project do not exist.
- **Whoever runs commands as the server's user, or can write the database file, can do everything.** The command line
  asks for no sign-in. The database and the attachments are not encrypted on disk.
- **`orylunex orbit` runs AI agents as your own user**, on text that others wrote. Claude Code's sandbox is what holds
  them back, and the runner refuses to start when a short trial shows that it does not. The settings `sandbox = false`,
  `localhost`, `network`, `allow_read` and `env` each open something on purpose. This part is new: try it first on a
  repository you can afford to lose work in, and keep no secret there.
