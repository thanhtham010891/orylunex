"""Checks that hold the web UI to its rules where a test can: the route lists
of the browser and the server agree, and TypeScript's strict settings stay on."""

import json
import re
from pathlib import Path

from orylunex.web import UI_ROUTES

FRONTEND = Path(__file__).parents[2] / "web"
ROUTES = FRONTEND / "src" / "app" / "routes.tsx"

STRICT_SETTINGS = (
    "strict",
    "noUncheckedIndexedAccess",
    "noUnusedLocals",
    "noUnusedParameters",
    "noFallthroughCasesInSwitch",
)


def _shape(path: str) -> str:
    """A path with its parameters replaced by `*`: `/tasks/:taskId` and `/tasks/{task_id}` are the same route."""
    return re.sub(r"(:\w+|\{\w+\})", "*", path)


def browser_routes(source: str) -> set[str]:
    """Paths of the `<Route>` elements of routes.tsx: `index` is `/`, the catch-all `*` is left out. Every route is
    nested in the layout route, which has no path of its own."""
    paths = {"/" + p for p in re.findall(r'<Route\b[^>]*\bpath="([^"]+)"', source) if p != "*"}
    # An optional last part, `/:pageId?`: the address with it, and the one without.
    paths |= {p.rpartition("/")[0] for p in paths if p.endswith("?")}
    paths = {p.removesuffix("?") for p in paths}
    if re.search(r"<Route\s+index\b", source):
        paths.add("/")
    return {_shape(p) for p in paths}


def test_the_server_answers_every_route_of_the_browser():
    """A route known only to the browser gives a 404 on reload or on a shared link."""
    browser = browser_routes(ROUTES.read_text())
    server = {_shape(p) for p in UI_ROUTES}
    assert browser == server, (
        f"Only in app/routes.tsx: {sorted(browser - server)}; only in UI_ROUTES of web.py: {sorted(server - browser)}"
    )


def test_route_lists_are_read_correctly():
    """The check itself works on a small route list."""
    source = """
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="tasks/:taskId/edit" element={<Edit />} />
        <Route path="wiki/:pageId?" element={<Wiki />} />
        <Route path="*" element={<NotFound />} />
      </Route>"""
    assert browser_routes(source) == {"/", "/tasks/*/edit", "/wiki", "/wiki/*"}


def test_typescript_strict_settings_stay_on():
    """Removing a strict setting would still type-check, so a test holds them."""
    options = json.loads((FRONTEND / "tsconfig.json").read_text())["compilerOptions"]
    off = [name for name in STRICT_SETTINGS if options.get(name) is not True]
    assert not off, f"Turn these settings back on in apps/web/tsconfig.json: {off}"


def test_the_build_manifest_is_not_served(tmp_path, static_dir):
    """The build writes `.vite/manifest.json` for the size check; the server serves only `assets/`."""

    from signing import make_app, signed_in

    (static_dir / ".vite").mkdir()
    (static_dir / ".vite" / "manifest.json").write_text("{}")
    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir)) as client:
        assert client.get("/.vite/manifest.json").status_code == 404
        assert client.get("/assets/app.js").status_code == 200
