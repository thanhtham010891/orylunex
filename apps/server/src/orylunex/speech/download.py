"""Fetches the files of a language, and keeps only what is exactly the version this Orylunex was made with."""

import hashlib
import os
import re
import tempfile
import time
from collections.abc import Callable
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from orylunex.core.files import give_to_owner_of, private_folder
from orylunex.speech.models import DETECTOR, FINDER, LANGUAGES, Language, ModelFile, SpeechFolder

_PART = 256 * 1024
_ANSWER_WITHIN = 30.0
"""Seconds without a byte after which a download is given up."""
_OURS = re.compile(r"\w[\w-]*-[0-9a-f]{8}\.(tzf|onnx|bin)\.gz")
_UNDER_WAY = ".download-"
_DAY = 86_400


class DownloadError(Exception):
    """A file could not be fetched or kept; the message says which and why."""


class _HttpsOnly(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        if not newurl.startswith("https://"):
            raise URLError("it leads to an address without https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_open = build_opener(_HttpsOnly()).open


def install(folder: SpeechFolder, language: Language, tell: Callable[[str], None]) -> None:
    """Fetches what is missing or damaged for `language`. What is whole is kept, and nothing is there by half."""
    for model in (DETECTOR, FINDER, language.model):
        try:
            if _is_whole(folder, model):
                continue
            tell(f"Downloading {model.source} ({model.size / 1_000_000:.0f} MB) from {model.url.split('/')[2]}...")
            private_folder(folder.path)
            _fetch(model, folder.path, tell)
            give_to_owner_of(folder.path.parent, [folder.path, folder.path / model.name])
        except (OSError, HTTPException) as exc:  # URLError, a time-out and a full disk are OSErrors
            raise DownloadError(f"{model.source} could not be downloaded: {exc}") from None
    _remove_old(folder.path)


def _is_whole(folder: SpeechFolder, model: ModelFile) -> bool:
    path = folder.file(model)
    if path is None:
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == model.sha256


def _fetch(model: ModelFile, folder: Path, tell: Callable[[str], None]) -> None:
    handle, name = tempfile.mkstemp(prefix=_UNDER_WAY, dir=folder)
    try:
        digest, size, quarters = hashlib.sha256(), 0, 0
        request = Request(model.url, headers={"User-Agent": "orylunex"})
        with os.fdopen(handle, "wb") as file, _open(request, timeout=_ANSWER_WITHIN) as answer:
            while size <= model.size and (part := answer.read(_PART)):
                digest.update(part)
                size += len(part)
                file.write(part)
                if quarters < size * 4 // model.size < 4:
                    quarters = size * 4 // model.size
                    tell(f"  {quarters * 25}%")
            file.flush()
            os.fsync(file.fileno())
        if size < model.size:
            raise DownloadError(f"{model.source} came only in part: the connection ended. Run the command again")
        if digest.hexdigest() != model.sha256:
            raise DownloadError(f"{model.source} is not the file that was expected. Nothing was kept of it")
        os.replace(name, folder / model.name)
    finally:
        Path(name).unlink(missing_ok=True)


def _remove_old(folder: Path) -> None:
    """The files of earlier versions, and what a download that was killed left: not one that may be under way."""
    used = {DETECTOR.name, FINDER.name, *(language.model.name for language in LANGUAGES.values())}
    for path in folder.iterdir():
        left = path.name.startswith(_UNDER_WAY) and path.stat().st_mtime < time.time() - _DAY
        if left or (_OURS.fullmatch(path.name) and path.name not in used):
            path.unlink(missing_ok=True)
