"""HTTP routes of file attachments."""

import re
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from orylunex.attachments.checks import IMAGE_TYPES, TEXT_TYPES, SizeLimits
from orylunex.attachments.service import AttachmentService
from orylunex.core.http import Guard, PathId, ResponseModel, allow_query
from orylunex.tasks.serializer import ActorRefOut, TaskFields

# Room for the multipart boundary and headers around the file itself.
MULTIPART_OVERHEAD = 64 * 1024
# The route that sends a file's bytes. They are sent as stored: images, PDFs and most audio are compressed already.
CONTENT_PATH = re.compile(r"/api/tasks/[^/]+/attachments/[^/]+/content")
UPLOAD_PATH = re.compile(r"/api/tasks/[^/]+/attachments")  # has its own limit on the size of a body


PAGE_VERSION = "X-Page-Version"
"""On the answer to a change of the files of a page: the version it has now. An edit under way goes on from it only
if it is one more than the version that edit began with: otherwise somebody else changed the page too, which saving has
to find out."""


def max_upload_bytes(limits: SizeLimits) -> int:
    """The most bytes an upload's body may have. What it holds is not known before it is read, so this is the limit of
    the largest kind of file; the limit of its own kind is checked after."""
    return limits.largest + MULTIPART_OVERHEAD


def content_disposition(kind: str, filename: str) -> str:
    """RFC 6266 header with an ASCII fallback name and the exact UTF-8 name."""
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in filename)
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


class AttachmentOut(ResponseModel):
    id: int
    task_id: int
    filename: str
    content_type: str
    size: int
    sha256: str
    created_at: str
    added_by: ActorRefOut | None


class AttachmentLimitsOut(ResponseModel):
    """The most bytes one file may have; `audio`: one of sound."""

    file: int
    audio: int


class AttachmentTaskFields(ResponseModel):
    attachments: int


def task_fields(attachments: AttachmentService) -> TaskFields:
    """`attachments`: number of files of each serialized task."""

    def fields(ids: list[int]) -> dict[int, dict[str, Any]]:
        files = attachments.counts(ids)
        return {i: {"attachments": files.get(i, 0)} for i in ids}

    return TaskFields(AttachmentTaskFields, fields)


def router(attachments: AttachmentService, guarded: Guard, read_session_again: Callable[[Request], None]) -> APIRouter:
    """`read_session_again` refuses a request whose session ended meanwhile: an upload reads its body itself, after
    the dependencies that ask this for the other routes."""
    api = APIRouter(prefix="/api")
    limits = attachments.size_limits

    @api.get("/attachment-limits", response_model=AttachmentLimitsOut, dependencies=allow_query())
    def attachment_limits() -> dict[str, Any]:
        return {"file": limits.file, "audio": limits.audio}

    @api.get("/tasks/{task_id}/attachments", response_model=list[AttachmentOut], dependencies=allow_query())
    def list_attachments(task_id: PathId) -> list[dict[str, Any]]:
        return guarded(lambda: [a.to_dict() for a in attachments.list(task_id)])

    @api.post("/tasks/{task_id}/attachments", status_code=201, response_model=AttachmentOut, dependencies=allow_query())
    async def upload_attachment(task_id: PathId, request: Request, response: Response) -> dict[str, Any]:
        """Upload one file as `multipart/form-data` with a single field named `file`. On a page, `X-Page-Version` is the
        version it has now: an edit under way goes on from it only if it is one more than the version that edit began
        with, as otherwise somebody else changed the page too."""
        if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
            raise HTTPException(status_code=415, detail="Expected multipart/form-data")
        length = request.headers.get("content-length")
        if length is None:
            raise HTTPException(status_code=411, detail="Content-Length is required")
        if not length.isdigit() or int(length) > max_upload_bytes(limits):
            raise HTTPException(status_code=413, detail=f"File is larger than {limits.largest // (1024 * 1024)} MB")
        # Before its bytes arrive, which are first put in a temporary file.
        await run_in_threadpool(guarded, lambda: attachments.check_disk(int(length)))
        try:
            form = await request.form(max_files=1, max_fields=0)
        except StarletteHTTPException as exc:  # raised by Starlette for malformed or over-limit forms
            if exc.status_code == 413:  # the body passed the limit as it arrived (BodyLimit)
                raise
            raise HTTPException(status_code=422, detail=f"Invalid multipart body: {exc.detail}") from None
        try:
            upload = form.get("file")
            if list(form.keys()) != ["file"] or not isinstance(upload, UploadFile):
                raise HTTPException(status_code=422, detail="The body must contain exactly one file field named 'file'")
            data = await upload.read(limits.largest + 1)  # `store` checks the limit of its type
            filename = upload.filename or ""
        finally:
            await form.close()
        await run_in_threadpool(read_session_again, request)
        # The file is checked and written before the lock is taken, and only its row is inserted under it.
        stored = await run_in_threadpool(guarded, lambda: attachments.store(filename, data))
        attachment, version = await run_in_threadpool(guarded, lambda: attachments.attach(task_id, stored))
        if version is not None:
            response.headers[PAGE_VERSION] = str(version)
        return attachment.to_dict()

    @api.get("/tasks/{task_id}/attachments/{attachment_id}", response_model=AttachmentOut, dependencies=allow_query())
    def get_attachment(task_id: PathId, attachment_id: PathId) -> dict[str, Any]:
        return guarded(lambda: attachments.get(task_id, attachment_id).to_dict())

    @api.get("/tasks/{task_id}/attachments/{attachment_id}/content", dependencies=allow_query("download"))
    def attachment_content(
        task_id: PathId, attachment_id: PathId, download: Literal["true", "false"] = "false"
    ) -> Response:
        """The file. Images are shown inline unless `download=true`; other types are always downloaded."""
        # The row is read under the lock, the bytes after it, a part at a time as they are sent.
        attachment = guarded(lambda: attachments.get(task_id, attachment_id))
        path = guarded(lambda: attachments.file_path(attachment))
        inline = attachment.content_type in IMAGE_TYPES and download == "false"
        media_type = attachment.content_type
        if media_type in TEXT_TYPES:
            media_type += "; charset=utf-8"
        return FileResponse(
            path,
            media_type=media_type,
            headers={
                "Content-Disposition": content_disposition("inline" if inline else "attachment", attachment.filename),
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
                "Cache-Control": "private, no-store",
                # SameOrigin refuses only the writes of other sites: without this, another site could load the file in
                # an <img> and tell from its load or error events whether it exists.
                "Cross-Origin-Resource-Policy": "same-origin",
            },
        )

    @api.delete("/tasks/{task_id}/attachments/{attachment_id}", status_code=204, dependencies=allow_query())
    def delete_attachment(task_id: PathId, attachment_id: PathId) -> Response:
        """On a page, `X-Page-Version` is the version it has now, to be used as after an upload."""
        version = guarded(lambda: attachments.delete(task_id, attachment_id))
        return Response(status_code=204, headers=None if version is None else {PAGE_VERSION: str(version)})

    return api
