"""`python -m orylunex.runner.managed` itself, with a fake `claude` and Orylunex behind HTTP."""

import json
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from runner_stage import FakeClient
from runner_world import World

from orylunex.runner.server import NotFoundError, PausedError, RefusedError, UnavailableError

CODES = {RefusedError: 401, NotFoundError: 404, PausedError: 409, UnavailableError: 503}


def serve(client):
    """The routes of the runner, answered by a `FakeClient`."""
    lock = threading.Lock()

    def answer(method, path, body):
        parts = path.partition("?")[0].strip("/").split("/")[1:]
        match method, *parts:
            case "GET", "ready":
                return client.ready("")
            case "GET", "notes":
                return {"notes": []}
            case "PUT", "sessions", talk:
                return client.session(talk, body)
            case "POST", "sessions":
                opened = client.open_session(body["project"], body["kind"], body["actor"], body.get("task"))
                return {"session": opened.number, "agent": opened.agent, "token": opened.token, "text": opened.text}
            case "POST", "sessions", number, "renew":
                return client.renew(int(number))
            case "POST", "sessions", number, "end":
                return client.end_session(int(number))
            case "PUT", "tasks", task, "code":
                return client.code(int(task), body["commit"])
            case "POST", "tasks", task, "unmerged":
                return client.unmerged(int(task), body["commit"])
            case "POST", "merges", proposal, "begin":
                return client.begin_merge(int(proposal))
            case "POST", "merges", proposal, "end":
                return client.end_merge(int(proposal), **body)
        raise NotFoundError

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
            try:
                with lock:
                    code, said = 200, answer(self.command, self.path, body) or {}
            except tuple(CODES) as exc:
                code, said = CODES[type(exc)], {}
            text = json.dumps(said).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        do_GET = do_PUT = do_POST = _answer

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Orbit:
    """The home folder, the project and its repository; `start` runs a runner there."""

    def __init__(self, tmp_path, shop, milestones):
        self.shop, self.home, self.fake = shop, tmp_path / "home", tmp_path / "fake"
        (self.fake / "handed").mkdir(parents=True)
        self.home.mkdir()
        source = Path(__file__).with_name("fake_claude.py").read_text()
        self.claude = self.fake / "claude"
        self.claude.write_text(f"#!{sys.executable}\n{source}")
        self.claude.chmod(0o755)
        self.world = World(SimpleNamespace(), milestones)
        self.client = FakeClient(self.world, self.fake / "handed")
        self.server = serve(self.client)
        self.workspace = self.home / ".orylunex-workspaces" / "3"
        self.copy = self.workspace / "repository"
        self.state = self.home / ".orylunex" / "orbit" / "3" / "state.json"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8"}
        self.process, self.lets = None, True

    def plan(self, **steps):
        (self.fake / "plan.json").write_text(json.dumps(steps))

    def calls(self):
        path = self.fake / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().split("\n")[:-1]] if path.exists() else []

    def text(self, more="", programs=""):
        return (
            f'repository = "{self.shop}"\nbase_branch = "main"\nsandbox = false\n{more}\n'
            f'[programs]\nclaude = "{self.claude}"\n{programs}'
        )

    def start(self, text=None, **more):
        self.said, self.places = [], 0
        begin = {
            "kind": "begin",
            "project": "WEB",
            "number": 3,
            "server": f"http://127.0.0.1:{self.server.server_port}",
            "lead": {"id": "act_pm000000", "token": "oryl_thetokenofthelead"},
            "text": self.text() if text is None else text,
            "folders": [str(self.home / ".orylunex")],
            "copy": "copy-1",
        }
        self.process = subprocess.Popen(
            [sys.executable, "-m", "orylunex.runner.managed"],
            env=self.env,
            cwd=self.home,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=(self.home / "stderr").open("wb"),
        )
        self.reader = threading.Thread(target=self._read, args=(self.process, self.said), daemon=True)
        self.reader.start()
        self.tell(**begin | more)

    def _read(self, process, heard):
        for line in process.stdout:
            said = json.loads(line)
            if said["kind"] == "may-start" and self.lets is not None:
                self.places += self.lets
                with suppress(ValueError, BrokenPipeError):  # the test closed its input
                    self.tell(
                        kind="may-start", id=said["id"], yes=self.lets, why="" if self.lets else "the others work"
                    )
            elif said["kind"] == "gives-back":
                self.places -= 1
            heard.append(said)

    def tell(self, **said):
        self.process.stdin.write(json.dumps(said).encode() + b"\n")
        self.process.stdin.flush()

    def of(self, kind):
        return [s for s in self.said if s["kind"] == kind]

    def until(self, true, seconds=60):
        end = time.monotonic() + seconds
        while not (found := true()):
            assert time.monotonic() < end and self.process.poll() is None, self.all()
            time.sleep(0.02)
        return found

    def all(self):
        return "\n".join(map(str, self.said)) + (self.home / "stderr").read_text()

    def doing(self, *names):
        return any(s.get("doing") in names or s.get("step") in names for s in self.of("state"))

    def ended(self, seconds=60):
        """The last thing it says, once it is gone."""
        self.process.wait(seconds)
        self.reader.join(5)
        assert self.said and self.said[-1]["kind"] == "ended", self.all()
        return self.said[-1]

    def stop(self):
        self.tell(kind="stop")
        return self.ended()

    def end(self):
        if self.process is not None and self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(60)
            finally:
                self.process.kill()
        self.server.shutdown()
        self.server.server_close()


def hidden(text):
    return re.search(r"\(\d+ characters hidden\)", text)
