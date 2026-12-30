---
title: Configuration
---

You don't have to configure anything to use Orylunex. Come here when you want another port, for example, or more room
for attachments. Working days, holidays and the time zone are not here. You set those in the web app, under
**Settings**.

## Change a setting

Settings go in the file `~/.orylunex/config.toml`. Start Orylunex once so that the folder exists, then create the file
yourself with any text editor. This example uses port 9000 and allows 20 GB of attachments:

```toml
port = 9000
max_files_mb = 20480
```

You only need the lines you want to change. Put text in quotes, but not numbers or `true` and `false`. Then restart
Orylunex and check the result:

```bash
orylunex config
```

This lists every setting, its value, and where the value comes from. If the file has a mistake, it says where.

## Address

| Setting    | Default       | Meaning                                                                                                                                         |
| ---------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `host`     | `"127.0.0.1"` | The address the web app listens on. The default is reached from this machine only                                                               |
| `port`     | `8764`        | Its port                                                                                                                                        |
| `mcp_host` | `"127.0.0.1"` | The address the MCP server for AI agents listens on                                                                                             |
| `mcp_port` | `8765`        | Its port                                                                                                                                        |
| `mcp_url`  | none          | The address at which agents reach that server, such as `"http://127.0.0.1:8765"`. The web app then also shows the settings of an agent for HTTP |

## Behind a proxy

What they are for is in [Access from other machines](network.md#through-a-proxy-with-https).

| Setting          | Default | Meaning                                                                                                                    |
| ---------------- | ------- | -------------------------------------------------------------------------------------------------------------------------- |
| `secure_cookies` | `false` | `true` when people reach the server over HTTPS. Their browser then refuses plain HTTP for this name for a year             |
| `allowed_hosts`  | none    | Other names people reach the server by, such as `["plan.example.com"]`. Needed behind a proxy, and with `host = "0.0.0.0"` |
| `trusted_proxy`  | none    | The IP address of the proxy right in front of the server. Password attempts are then counted for each visitor              |

## Files

| Setting        | Default                            | Meaning                                                                              |
| -------------- | ---------------------------------- | ------------------------------------------------------------------------------------ |
| `files`        | `attachments/` beside the database | Where attached files are kept. A relative path starts at the folder of `config.toml` |
| `max_files_mb` | `10240`                            | How many megabytes all attachments may take together. `0` means no limit             |

You can't choose the database in this file. To use another one, put `--db` and its path before the command, as in
`orylunex --db ~/work/plan.db serve`. Orylunex then reads `config.toml` from the folder of that database, here `~/work`.

## Backups

What they are for is in [Back up](maintenance.md#back-up).

| Setting          | Default                        | Meaning                                                                                                          |
| ---------------- | ------------------------------ | ---------------------------------------------------------------------------------------------------------------- |
| `backups_kept`   | `7`                            | How many daily backups are kept, 365 at most. `0` turns them off                                                 |
| `backups_folder` | `backups/` beside the database | A folder that exists already, for example on another disk. A relative path starts at the folder of `config.toml` |

## Fine tuning

You will rarely need these.

| Setting              | Default | Meaning                                                                                 |
| -------------------- | ------- | --------------------------------------------------------------------------------------- |
| `scheduler_interval` | `60`    | Seconds between two rounds of the background work, such as making the runs of schedules |
| `slow_request_ms`    | `200`   | Requests that take at least this many milliseconds are written to the log               |
| `read_connections`   | `2`     | How many connections read the database side by side                                     |
| `full_tracebacks`    | `false` | `true` writes errors to the log with their full text, which can quote what people wrote |

## Environment variables

You can also use environment variables. Write the name in capitals and put `ORYLUNEX_` in front, so `port` becomes
`ORYLUNEX_PORT`. Use `1` for `true`, and commas between the items of a list.

```bash
ORYLUNEX_PORT=9000 orylunex serve
```

When a setting is given in several places, an option of the command such as `--port` wins, then the variable, then
`config.toml`. `ORYLUNEX_DB` chooses the database, as `--db` does.

Orylunex [in the background](maintenance.md#run-in-the-background) does not see the variables of your terminal, so use
`config.toml` there.
