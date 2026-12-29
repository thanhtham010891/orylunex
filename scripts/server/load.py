"""Load test of one org on this machine: several users at once, each
mostly reading and sometimes writing, against a server started here on 127.0.0.1 over a seeded temp database.
Never point it at a real host: it only ever talks to the server it starts.

    uv run python scripts/server/load.py [tasks] [--users N] [--seconds S]

Three cases, each for S seconds: the mix above; every user reading lists; and the same lists while two more users read
the timeline of the whole org without a pause. A timeline holds one of the server's few read connections while its
rows are read, and Python's lock while it is computed, so the last two compared show how long the lists wait for it.

Prints requests per second and the median and 95th percentile time of each kind of request."""

import argparse
import http.client
import importlib
import json
import os
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))  # scripts/server/ is not a package
bench = importlib.import_module("bench")

HOST = "127.0.0.1"
Mix = list[tuple[str, int]]  # kind of request, weight
MIX: Mix = [("list", 7), ("stats", 1), ("timeline", 1), ("update", 1)]
LISTS: Mix = [("list", 1)]
WHOLE_TIMELINE: Mix = [("timeline of all", 1)]
TIMELINE_USERS = 2  # as many as the server's read connections by default (config.DEFAULT_READ_CONNECTIONS)


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        port: int = s.getsockname()[1]
        return port


def start_server(db: Path, port: int) -> tuple[subprocess.Popen[bytes], dict[str, str]]:
    """The server, and the headers of a session signed in on it."""
    env = {
        **os.environ,
        "ORYLUNEX_DB": str(db),
        "ORYLUNEX_SCHEDULER_INTERVAL": "0",
        "ORYLUNEX_BACKUPS_KEPT": "0",
        "ORYLUNEX_SLOW_REQUEST_MS": "60000",
    }
    command = [sys.executable, "-m", "uvicorn", "orylunex.app:create_app", "--factory", "--host", HOST]
    server = subprocess.Popen([*command, "--port", str(port), "--log-level", "warning"], env=env)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            return server, sign_in(port)
        except OSError:
            time.sleep(0.1)
    server.terminate()
    raise RuntimeError("the server did not start")


class Conflict(Exception):
    """409: another user changed the task in between."""


def sign_in(port: int) -> dict[str, str]:
    """Signs in as the web UI does: the cookie and the key that every other request sends."""
    connection = http.client.HTTPConnection(HOST, port, timeout=60)
    try:
        data = json.dumps({"name": bench.NAME, "password": bench.PASSWORD})
        connection.request("POST", "/api/session", body=data, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read()
    finally:
        connection.close()
    if response.status != 200:
        raise RuntimeError(f"signing in: {response.status}")
    cookie = (response.getheader("Set-Cookie") or "").split(";")[0]
    return {"Cookie": cookie, bench.KEY_HEADER: json.loads(payload)["key"]}


def call(
    port: int, session: dict[str, str], method: str, path: str, body: dict[str, object] | None = None
) -> dict[str, Any]:
    """One request of the signed-in person to the local server (127.0.0.1 only)."""
    connection = http.client.HTTPConnection(HOST, port, timeout=60)
    try:
        data = json.dumps(body).encode() if body is not None else None
        connection.request(method, path, body=data, headers={"Content-Type": "application/json", **session})
        response = connection.getresponse()
        payload = response.read()
    finally:
        connection.close()
    if response.status == 409:
        raise Conflict
    if response.status >= 400:
        raise RuntimeError(f"{method} {path}: {response.status}")
    result: dict[str, Any] = json.loads(payload or b"{}")
    return result


def user(
    port: int,
    session: dict[str, str],
    ids: dict[str, int],
    until: float,
    times: dict[str, list[float]],
    lock: threading.Lock,
    mix: Mix,
) -> None:
    rng = random.SystemRandom()
    kinds = [kind for kind, weight in mix for _ in range(weight)]
    while time.monotonic() < until:
        kind = rng.choice(kinds)
        start = time.perf_counter()
        if kind == "list":
            call(port, session, "GET", f"/api/tasks?limit=50&offset={rng.randrange(0, 2000, 50)}")
        elif kind == "stats":
            call(port, session, "GET", "/api/stats")
        elif kind == "timeline":
            call(port, session, "GET", f"/api/timeline?project={ids['project']}")
        elif kind == "timeline of all":
            call(port, session, "GET", "/api/timeline")
        else:
            task = call(port, session, "GET", f"/api/tasks/{ids['task']}")
            with suppress(Conflict):  # another user changed it in between: a real conflict
                call(
                    port,
                    session,
                    "PATCH",
                    f"/api/tasks/{ids['task']}",
                    {"title": f"T {start}", "version": task["version"]},
                )
        with lock:
            times[kind].append((time.perf_counter() - start) * 1000)


def measure(
    title: str, port: int, session: dict[str, str], ids: dict[str, int], seconds: float, mixes: list[Mix]
) -> None:
    """Runs one user per mix of `mixes` at once for `seconds`, and prints what each kind of request took."""
    times: dict[str, list[float]] = {kind: [] for mix in mixes for kind, _ in mix}
    lock = threading.Lock()
    until = time.monotonic() + seconds
    threads = [threading.Thread(target=user, args=(port, session, ids, until, times, lock, mix)) for mix in mixes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    total = sum(len(v) for v in times.values())
    print(f"{title}: {len(mixes)} users, {seconds:.0f} s: {total / seconds:.1f} requests/s")
    for kind, values in times.items():
        if values:
            p95 = statistics.quantiles(values, n=20)[-1] if len(values) > 1 else values[0]
            print(
                f"  {kind:<15} {len(values):>5} requests  median {statistics.median(values):7.1f} ms  p95 {p95:7.1f} ms"
            )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Load test of one org on this machine.")
    parser.add_argument("tasks", type=int, nargs="?", default=10000)
    parser.add_argument("--users", type=int, default=8)
    parser.add_argument("--seconds", type=float, default=15, help="of each of the three cases")
    args = parser.parse_args(argv)
    n, users, seconds = args.tasks, args.users, args.seconds
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        ids = bench.seed(folder, n)
        port = free_port()
        server, session = start_server(folder / "b.db", port)
        try:
            print(f"{n} tasks")
            measure("mix", port, session, ids, seconds, [MIX] * users)
            measure("lists alone", port, session, ids, seconds, [LISTS] * users)
            beside = [LISTS] * users + [WHOLE_TIMELINE] * TIMELINE_USERS
            measure("lists beside timelines of the whole org", port, session, ids, seconds, beside)
        finally:
            server.terminate()
            server.wait(10)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
