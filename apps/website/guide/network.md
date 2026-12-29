---
title: Access from other machines
sidebar: Remote access
---

When you install Orylunex, only that same machine can open it. If you want to work with others, there are two ways to
let them in.

|           | On a private network                 | Through a proxy with HTTPS                             |
| --------- | ------------------------------------ | ------------------------------------------------------ |
| For       | An office, a home, a VPN             | A server that people reach over the internet           |
| You need  | The machine's address on the network | A domain name, and a web server such as nginx or Caddy |
| Passwords | Cross the network without encryption | Are encrypted                                          |

:::danger[Caution]
Never open the port of Orylunex to the internet directly. It has no encryption of its own, so others could read
passwords on the way. Use a proxy with HTTPS.
:::

## On a private network

1. Find the address of the machine on your network, such as `192.168.1.20`. On a Mac it is in the network settings of
   the system. On Linux, `hostname -I` shows it.
2. Write it in `~/.orylunex/config.toml`. Make the file if it is not there:

```toml
host = "192.168.1.20"
```

3. Restart: `orylunex service restart`, or stop `orylunex serve` and start it again.
4. Open `http://192.168.1.20:8764`. Use this address on the machine itself too, because `127.0.0.1` no longer works.

Then [invite people](people.md#invite-someone).

## Through a proxy with HTTPS

The proxy takes the requests from the internet over HTTPS and passes them on to Orylunex, on the same machine. Orylunex
stays on `127.0.0.1`. For a site at `plan.example.com`, write in `config.toml`:

```toml
secure_cookies = true
allowed_hosts = ["plan.example.com"]
trusted_proxy = "127.0.0.1"
```

| Line             | Why                                                                                                                                                                                                                             |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `secure_cookies` | The browser sends the sign-in over HTTPS only. It then refuses plain HTTP for this name for a year, so turn this on only when HTTPS works                                                                                       |
| `allowed_hosts`  | Orylunex answers only to names it knows                                                                                                                                                                                         |
| `trusted_proxy`  | The address of the proxy as Orylunex sees it. Orylunex blocks an address for a while after too many wrong passwords. With this line it counts them for each visitor. Without it, the mistakes of one visitor can block everyone |

With [Caddy](https://caddyserver.com/docs/quick-starts/reverse-proxy), this is the whole configuration. Caddy gets the
certificate for HTTPS by itself:

```text
plan.example.com {
  reverse_proxy 127.0.0.1:8764
}
```

Another proxy has to do two things, which Caddy does by itself:

- pass on the name the visitor asked for, in the header `Host`
- add the visitor's address to the header `X-Forwarded-For`. In nginx, use `$proxy_add_x_forwarded_for`. A proxy that
  passes on the visitor's own header unchanged lets anyone hide behind other addresses.

Restart Orylunex, then open `https://plan.example.com`.

Other programs on the proxy's machine can reach Orylunex directly and pretend to come from any address. Only run
programs there that you trust.

## Check what is set

```bash
orylunex config
```

It lists every setting with where it comes from, and says if something in `config.toml` is wrong. All settings are in
[Configuration](settings.md).
