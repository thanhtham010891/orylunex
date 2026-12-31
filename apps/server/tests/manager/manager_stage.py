"""The manager, with the runners it starts, and all they meet."""

import json
import time

from orylunex.manager.keeper import Times
from orylunex.manager.manager import Manager, Orylunex
from orylunex.manager.server import Server
from orylunex.orbit.wire import Wire, socket_path

QUICK = Times(stop=20, again=(0.2, 0.3, 0.4), missing=0.3, missing_for=60, write=0.1)
VERSION = "9.9.9"


class Stage:
    """The manager with its socket, real runners, a fake `claude` and Orylunex behind HTTP. `web` is the web app."""

    def __init__(self, orbit, services, db, path):
        self.orbit, self.home, self.services, self.db, self.path = orbit, orbit.home, services, db, path
        home = orbit.home
        self.admin = {"id": services.actors.list()[0].id, "name": "Me", "kind": "human"}
        self.project = services.projects.add("Web", code="WEB")
        self.pm = services.actors.add_agent("lead-1", {self.project.id: "pm"})
        orbit.state = home / ".orylunex" / "orbit" / str(self.project.id) / "state.json"
        orbit.workspace = home / ".orylunex-workspaces" / str(self.project.id)
        self.folder, self.managers = orbit.state.parent, []
        self.web = Wire(socket_path(), VERSION, path)
        self.configure(orbit.text())

    def configure(self, text):
        stored = self.services.orbit.configuration(self.project.id)
        self.services.orbit.configure(self.project.id, text, stored.version, self.folders())

    def folders(self):
        return [str(self.home / ".orylunex")]

    def manage(self, times=QUICK, version=VERSION, **more):
        s = self.services
        server = f"http://127.0.0.1:{self.orbit.server.server_port}"
        of = Orylunex(s.orbit, s.orbit_questions, s.projects, s.actors, s.callers, server, self.folders, socket_path())
        manager = Manager(of, times=times, **more)
        server = Server(socket_path(), version, self.path, manager.answer, manager.follow)
        self.managers.append((manager, server))
        manager.go_on()
        server.serve()
        return manager

    def ask(self, command, **more):
        return self.web.ask(command, project=self.project.id, by=self.admin, **more)

    def until(self, *doing, seconds=20):
        """The first state it is told of that is one of these."""
        end, seen = time.monotonic() + seconds, []
        for state in self.web.follow(self.project.id):
            seen.append(state)
            if state is not None and state["doing"] in doing:
                return state
            assert time.monotonic() < end, [s for s in seen if s]
        raise AssertionError

    def state_file(self):
        return json.loads(self.orbit.state.read_text())

    def wanted(self):
        return self.services.orbit.orbit(self.project.id)

    def close(self):
        for manager, server in self.managers:
            manager.close()
            server.close()
