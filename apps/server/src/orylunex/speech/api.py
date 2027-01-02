"""HTTP routes of speech: which languages a browser can turn into text, and the files it does that with."""

from typing import Any

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse

from orylunex.core.errors import NotFoundError
from orylunex.core.http import Guard, ResponseModel, allow_query
from orylunex.speech.models import DETECTOR, FINDER, SpeechFolder


class SpokenLanguageOut(ResponseModel):
    """`model`: the name of its file. `size`: the bytes a browser loads the first time, without those every
    language needs."""

    code: str
    name: str
    model: str
    size: int


class SpeechOut(ResponseModel):
    """`languages` is empty when speech is off, or none is installed. `detector` finds where somebody speaks, `finder`
    in which language: the names of their files."""

    languages: list[SpokenLanguageOut]
    detector: str
    finder: str


def router(folder: SpeechFolder, on: bool, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api/speech")

    @api.get("", response_model=SpeechOut, dependencies=allow_query())
    def get_speech() -> dict[str, Any]:
        languages = folder.languages() if on else []
        return {
            "languages": [
                {
                    "code": language.code,
                    "name": language.name,
                    "model": language.model.name,
                    "size": language.model.size,
                }
                for language in languages
            ],
            "detector": DETECTOR.name,
            "finder": FINDER.name,
        }

    @api.get("/files/{name}", dependencies=allow_query())
    def get_file(name: str) -> Response:
        """A file named by `GET /api/speech`, as it is stored: gzip."""

        def path() -> Any:
            languages = folder.languages() if on else []
            files = {model.name: folder.file(model) for model in (DETECTOR, FINDER, *(x.model for x in languages))}
            if not languages or files.get(name) is None:
                raise NotFoundError("This file is not installed")
            return files[name]

        # The name changes with the content, so a browser that has it never asks again. Nothing compresses gzip again.
        headers = {"Cache-Control": "private, max-age=31536000, immutable"}
        return FileResponse(guarded(path), media_type="application/gzip", headers=headers)

    return api
