"""The files that turn speech into text, and where they are kept. The browser uses them: the server only hands them
out. They are not part of Orylunex: `orylunex speech install` fetches them, and nothing else does."""

import os
from dataclasses import dataclass
from pathlib import Path

# One fixed version of them, whatever comes after it.
_SOURCE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/688bb321efd4609a4ff1378647faba0a6ce4e48e/models/"


@dataclass(frozen=True)
class ModelFile:
    source: str
    size: int
    sha256: str

    @property
    def name(self) -> str:
        """Its name here, which another version never has: browsers keep the file for good."""
        stem, rest = self.source.split(".", 1)
        return f"{stem}-{self.sha256[:8]}.{rest}"

    @property
    def url(self) -> str:
        return _SOURCE + self.source


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    model: ModelFile


DETECTOR = ModelFile(
    "silero_vad.onnx.gz", 1_936_861, "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13"
)
"""Finds where somebody speaks. Every language needs it, and the next one."""
FINDER = ModelFile("tinylid.bin.gz", 3_877_996, "40237963d6012b31ac8a62a3efe887f0a1a1a07ed6dd99bf0b3e48b739029876")
"""Finds which language somebody speaks."""

LANGUAGES = {
    language.code: language
    for language in (
        Language(
            "en",
            "English",
            ModelFile(
                "en-es-it-pt.tzf.gz", 32_201_841, "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20"
            ),
        ),
        Language(
            "vi",
            "Vietnamese",
            ModelFile("vi.tzf.gz", 36_794_068, "57435cb0ccc03aabd571b15fe550dcb5474f7abc75d4e7f541aaa7d5cf6d25fe"),
        ),
    )
}


class SpeechFolder:
    def __init__(self, db_path: Path | str):
        self.path = Path(db_path).absolute().parent / "speech"

    def file(self, model: ModelFile) -> Path | None:
        """Where it is, or None: it is not installed. Its content was checked before it got its name."""
        path = self.path / model.name
        try:
            return path if path.stat().st_size == model.size and os.access(path, os.R_OK) else None
        except OSError:
            return None

    def languages(self) -> list[Language]:
        """Those that can be used."""
        if self.file(DETECTOR) is None or self.file(FINDER) is None:
            return []
        return [language for language in LANGUAGES.values() if self.file(language.model)]
