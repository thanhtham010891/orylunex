"""Serves the built web UI (see apps/web/): the HTML shell on every UI route, and the bundles."""

import base64
import hashlib
import re
from os import PathLike, stat_result
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

STATIC_DIR = Path(__file__).parent / "static"

# Client-side routes of the single-page UI: all serve the same HTML shell.
UI_ROUTES = (
    "/",
    "/waiting",
    "/activity",
    "/milestones",
    "/tasks",
    "/trash",
    "/settings",
    "/settings/agents",
    "/settings/account",
    "/settings/people",
    "/join",
    "/tasks/new",
    "/tasks/{task_id}",
    "/tasks/{task_id}/edit",
    "/tasks/{task_id}/files/{attachment_id}",
    "/projects/new",
    "/projects/{project_id}",
    "/projects/{project_id}/tasks",
    "/projects/{project_id}/edit",
    "/projects/{project_id}/orbit",
    "/projects/{project_id}/wiki",
    "/projects/{project_id}/wiki/{page_id}",
    "/proposals/{proposal_id}",
    "/schedules",
    "/schedules/new",
    "/schedules/{schedule_id}",
    "/schedules/{schedule_id}/edit",
)
# What a browser without a session may GET: the pages draw the sign-in screen, and hold no data.
OPEN_PAGES = (*UI_ROUTES, "/inbox", "/team")


# A script written in the page itself (the theme, set before the first paint): allowed by the hash of its text.
_INLINE_SCRIPT = re.compile(rb"<script>(.*?)</script>", re.DOTALL)


def page_policy(html: bytes) -> str:
    """The Content-Security-Policy of the page: its own files and inline scripts only, images also as data: (the
    icon) and blob: URLs, sound as blob: ones, no plugins, no <base>, forms sent only here. SecurityHeaders adds
    frame-ancestors."""
    hashes = "".join(
        f" 'sha256-{base64.b64encode(hashlib.sha256(script).digest()).decode()}'"
        for script in _INLINE_SCRIPT.findall(html)
    )
    return (
        f"default-src 'self'; script-src 'self'{hashes}; style-src 'self'; img-src 'self' data: blob:; "
        "media-src 'self' blob:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'"
    )


class Bundles(StaticFiles):
    """The built files of assets/. Vite puts a hash of the content in each name, so a browser keeps them for good and
    asks for new names after an update; index.html, which names them, is checked on every visit. A missing file is an
    error answered elsewhere, without this header: it may exist after the next build."""

    def file_response(
        self, full_path: str | PathLike[str], stat_result: stat_result, scope: Scope, status_code: int = 200
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def html_shell(static_dir: Path, status: int = 200) -> Response:
    """The page of every UI route, which draws what its address asks for."""
    index_file = static_dir / "index.html"
    if not index_file.exists():
        return JSONResponse(
            {"detail": "Frontend is not built. Run: pnpm install && pnpm -C apps/web run build"},
            status_code=503,
        )
    # Read on each visit, as the file is: a new build brings a new theme script, and its hash with it.
    policy = page_policy(index_file.read_bytes())
    return FileResponse(index_file, status, headers={"Cache-Control": "no-cache", "Content-Security-Policy": policy})


def mount_ui(app: FastAPI, static_dir: Path) -> None:
    """`static_dir` holds index.html and assets/."""

    def index() -> Response:
        return html_shell(static_dir)

    for route in UI_ROUTES:
        app.add_api_route(route, index, methods=["GET"], include_in_schema=False)

    def to_home(request: Request) -> RedirectResponse:
        """Home was called the Inbox: its old links open Home, with their filters. Here, not in the UI, so the first
        visit loads nothing more for it."""
        query = request.url.query
        return RedirectResponse(f"/?{query}" if query else "/", status_code=308)

    def to_activity(request: Request) -> RedirectResponse:
        """Activity was called Team: its old links open it, for the same project."""
        query = request.url.query
        return RedirectResponse(f"/activity?{query}" if query else "/activity", status_code=308)

    app.add_api_route("/inbox", to_home, methods=["GET"], include_in_schema=False)
    app.add_api_route("/team", to_activity, methods=["GET"], include_in_schema=False)

    app.mount("/assets", Bundles(directory=static_dir / "assets", check_dir=False), name="assets")
