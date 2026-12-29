---
title: Use the API
---

The web app uses a JSON API, and your own scripts can use it too. Orylunex is still a beta, so a new version may change
the API. The [changelog](/changelog/) tells you when that happens.

For an AI program, use [MCP](ai-agents.md) instead.

## Sign in

A script signs in as a person, with a name and a password. The answer gives you a cookie and a `key`. Send both with
every request. The key goes in the header `X-Orylunex-Key`.

```bash
curl -c cookies.txt http://127.0.0.1:8764/api/session \
  -H 'Content-Type: application/json' \
  -d '{"name": "alice", "password": "…"}'
```

```json
{
  "person": { "id": 1, "name": "alice", "access": "admin", "version": 2 },
  "expires_at": "2027-01-11T06:19:07.719091+00:00",
  "key": "…"
}
```

The examples below read the key from a variable, so set that first:

```bash
KEY='the key from the answer'
```

What the script does shows in the history under that person's name. The sign-in lasts 14 days. Keep `cookies.txt` and
the key as you would keep the password.

## Read

The tasks of project 1:

```bash
curl -b cookies.txt -H "X-Orylunex-Key: $KEY" \
  'http://127.0.0.1:8764/api/tasks?project=1'
```

## Create

```bash
curl -b cookies.txt -H "X-Orylunex-Key: $KEY" \
  -H 'Content-Type: application/json' \
  -d '{"title": "Call the printer", "project_id": 1, "due": "2027-01-20"}' \
  http://127.0.0.1:8764/api/tasks
```

The answer is the task, with its `id` and its `version`.

## Change

Every change names the `version` of the task you read. If someone changed the task since then, nothing is saved. You get
a 409 with the code `version_conflict`, and the task as it is now under `current`. Look at it, then try again with its
version.

```bash
curl -b cookies.txt -H "X-Orylunex-Key: $KEY" -X PATCH \
  -H 'Content-Type: application/json' \
  -d '{"version": 1, "status": "done"}' \
  http://127.0.0.1:8764/api/tasks/72
```

## Delete

To delete a task, put its `version` in the address. The task goes to the trash. Every request that changes something
needs the header `Content-Type: application/json`, even one without a body like this:

```bash
curl -b cookies.txt -H "X-Orylunex-Key: $KEY" -X DELETE \
  -H 'Content-Type: application/json' \
  'http://127.0.0.1:8764/api/tasks/72?version=2'
```

## When it fails

The answer is JSON, with the reason in `detail` and most often a short `code` for your script:

| Status | Means                                                                                                                   |
| ------ | ----------------------------------------------------------------------------------------------------------------------- |
| 400    | Orylunex doesn't know the name in the address (`unknown_host`). See `allowed_hosts` in [Configuration](settings.md)     |
| 401    | The cookie or the key is missing or no longer valid (`signed_out`), or the name or password is wrong (`sign_in_failed`) |
| 403    | Only an admin may do this, or the header `Content-Type` is missing (`cross_site`)                                       |
| 404    | It does not exist                                                                                                       |
| 409    | Somebody changed it meanwhile (`version_conflict`), or a rule forbids it, such as finishing a task that is `blocked`    |
| 422    | A field is missing or wrong. `detail` tells you which                                                                   |
| 429    | Too many wrong passwords. Wait a minute                                                                                 |
| 503    | The database is busy (`busy`). Try again after the seconds in the header `Retry-After`                                  |
