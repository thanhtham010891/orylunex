import hashlib
import io
import os
import re
import shlex
from dataclasses import replace
from http.client import IncompleteRead
from urllib.error import URLError
from urllib.request import Request

import pytest
from signing import make_app, signed_in

from orylunex import config
from orylunex.cli import main
from orylunex.core.middleware import COMPRESS_FROM_BYTES
from orylunex.speech import api, download, models

DETECTOR, FINDER, ENGLISH, VIETNAMESE = b"detector", b"finder", b"english model", b"vietnamese" * COMPRESS_FROM_BYTES
CONTENTS = {
    "silero_vad.onnx.gz": DETECTOR,
    "tinylid.bin.gz": FINDER,
    "en-es-it-pt.tzf.gz": ENGLISH,
    "vi.tzf.gz": VIETNAMESE,
}


def small(model):
    content = CONTENTS[model.source]
    return replace(model, size=len(content), sha256=hashlib.sha256(content).hexdigest())


@pytest.fixture
def asked(monkeypatch):
    """The addresses asked for, each answered with a small file instead of the real one."""
    monkeypatch.delenv("ORYLUNEX_SPEECH", raising=False)
    for name in ("DETECTOR", "FINDER"):
        model = small(getattr(models, name))
        for module in (models, download, api):
            monkeypatch.setattr(module, name, model)
    for code, language in models.LANGUAGES.items():
        monkeypatch.setitem(models.LANGUAGES, code, replace(language, model=small(language.model)))
    urls = []

    def answer(request, timeout):
        urls.append(request.full_url)
        return io.BytesIO(CONTENTS[request.full_url.rsplit("/", 1)[-1]])

    monkeypatch.setattr(download, "_open", answer)
    return urls


def run(folder, *args):
    return main(["--db", str(folder / "orylunex.db"), *args])


def kept(folder):
    return sorted(path.name for path in (folder / "speech").iterdir())


@pytest.fixture
def served(tmp_path, static_dir, monkeypatch):
    def serve(on="1"):
        monkeypatch.setenv("ORYLUNEX_SPEECH", on)
        return signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir))

    return serve


def test_the_real_files_are_named_by_their_content():
    assert models.DETECTOR.name == "silero_vad-4f4fd094.onnx.gz"
    assert models.LANGUAGES["vi"].model.name == "vi-57435cb0.tzf.gz"
    for model in (models.DETECTOR, models.FINDER, *(language.model for language in models.LANGUAGES.values())):
        assert model.url.startswith("https://")
        assert "/main/" not in model.url  # a branch: its files change
        assert len(model.sha256) == 64


def test_install_fetches_what_is_missing_and_only_that(tmp_path, asked, capsys):
    assert run(tmp_path, "speech", "install", "vi") == 0
    assert [url.rsplit("/", 1)[-1] for url in asked] == ["silero_vad.onnx.gz", "tinylid.bin.gz", "vi.tzf.gz"]
    assert "Speech is off" in capsys.readouterr().out
    assert run(tmp_path, "speech", "install", "vi", "en", "en") == 0
    assert [url.rsplit("/", 1)[-1] for url in asked[3:]] == ["en-es-it-pt.tzf.gz"]
    assert len(kept(tmp_path)) == 4
    assert [language.code for language in models.SpeechFolder(tmp_path / "orylunex.db").languages()] == ["en", "vi"]


@pytest.mark.parametrize("sent", [b"another detect0r", b"detectoR"])
def test_a_file_that_is_not_the_expected_one_is_not_kept(tmp_path, asked, capsys, monkeypatch, sent):
    monkeypatch.setitem(CONTENTS, "silero_vad.onnx.gz", sent)
    assert run(tmp_path, "speech", "install", "vi") == 1
    assert "silero_vad.onnx.gz is not the file that was expected" in capsys.readouterr().err
    assert kept(tmp_path) == []


def test_a_connection_that_ends_early_says_so(tmp_path, asked, capsys, monkeypatch):
    monkeypatch.setitem(CONTENTS, "silero_vad.onnx.gz", DETECTOR[:-1])
    assert run(tmp_path, "speech", "install", "vi") == 1
    assert "came only in part" in capsys.readouterr().err
    assert kept(tmp_path) == []


def test_ctrl_c_stops_it_without_a_traceback(tmp_path, asked, capsys, monkeypatch):
    def stop(_request, timeout):
        raise KeyboardInterrupt

    monkeypatch.setattr(download, "_open", stop)
    assert run(tmp_path, "speech", "install", "vi") == 1
    assert "Stopped" in capsys.readouterr().err
    assert kept(tmp_path) == []


def test_a_download_never_leaves_https():
    first = Request("https://example.com/a")
    follow = download._HttpsOnly().redirect_request
    assert follow(first, None, 302, "", {}, "https://example.com/b").full_url == "https://example.com/b"
    with pytest.raises(URLError):
        follow(first, None, 302, "", {}, "http://example.com/b")


def test_install_repairs_a_damaged_file_and_clears_old_ones(tmp_path, asked):
    run(tmp_path, "speech", "install", "vi")
    folder = tmp_path / "speech"
    damaged = folder / models.LANGUAGES["vi"].model.name
    damaged.write_bytes(b"x" * len(VIETNAMESE))
    for name in ("vi-0123abcd.tzf.gz", ".download-old", ".download-new", "mine.txt"):
        (folder / name).write_bytes(b"")
    os.utime(folder / ".download-old", (0, 0))
    assert run(tmp_path, "speech", "install", "vi") == 0
    assert damaged.read_bytes() == VIETNAMESE
    assert {".download-new", "mine.txt"} < set(kept(tmp_path))
    assert not {"vi-0123abcd.tzf.gz", ".download-old"} & set(kept(tmp_path))


@pytest.mark.parametrize("error", [URLError("no route to host"), TimeoutError("timed out"), IncompleteRead(b"")])
def test_a_download_that_fails_says_why_and_leaves_nothing(tmp_path, asked, capsys, monkeypatch, error):
    def fail(_request, timeout):
        raise error

    monkeypatch.setattr(download, "_open", fail)
    assert run(tmp_path, "speech", "install", "en") == 1
    assert "Error: silero_vad.onnx.gz could not be downloaded" in capsys.readouterr().err
    assert kept(tmp_path) == []


def test_install_needs_the_folder_of_the_database(tmp_path, asked, capsys):
    assert run(tmp_path / "typo", "speech", "install", "vi") == 1
    assert "there is no folder" in capsys.readouterr().err
    assert asked == []


def test_config_says_when_speech_is_on_and_cannot_work(tmp_path, asked, capsys, monkeypatch):
    def noted():
        assert run(tmp_path, "config") == 0
        found = re.search(r"no language is installed.*: orylunex (.+)", capsys.readouterr().out)
        return found and shlex.split(found[1])

    assert not noted()
    monkeypatch.setenv("ORYLUNEX_SPEECH", "1")
    assert noted()
    assert main(noted()) == 0  # the command it gives works as it is, for the same database
    assert len(kept(tmp_path)) == 4
    assert "Speech is off" not in capsys.readouterr().out
    assert not noted()


def test_a_browser_gets_the_languages_that_are_installed(tmp_path, asked, served):
    with served() as client:
        assert client.get("/api/speech").json()["languages"] == []
        run(tmp_path, "speech", "install", "vi")  # while it runs: no restart is needed
        speech = client.get("/api/speech").json()
        (vietnamese,) = speech["languages"]
        assert (vietnamese["code"], vietnamese["name"]) == ("vi", "Vietnamese")
        assert vietnamese["size"] == len(VIETNAMESE)
        for name, content in (
            (vietnamese["model"], VIETNAMESE),
            (speech["detector"], DETECTOR),
            (speech["finder"], FINDER),
        ):
            answer = client.get(f"/api/speech/files/{name}")
            assert (answer.status_code, answer.content) == (200, content)
            assert answer.headers["content-type"] == "application/gzip"
            assert "content-encoding" not in answer.headers
            assert answer.headers["cache-control"] == "private, max-age=31536000, immutable"
        for name in ("orylunex.db", "..%2Forylunex.db", models.LANGUAGES["en"].model.name):
            assert client.get(f"/api/speech/files/{name}").status_code == 404


def test_nothing_is_offered_while_speech_is_off_or_to_a_stranger(tmp_path, asked, served):
    run(tmp_path, "speech", "install", "vi")
    name = models.LANGUAGES["vi"].model.name
    with served(on="0") as client:
        assert client.get("/api/speech").json()["languages"] == []
        assert client.get(f"/api/speech/files/{name}").status_code == 404
    with served() as client:
        client.cookies.clear()
        for path in ("", f"/files/{name}"):
            assert client.get(f"/api/speech{path}").status_code == 401


def test_a_file_cut_short_since_does_not_count(tmp_path, asked):
    run(tmp_path, "speech", "install", "vi")
    folder = models.SpeechFolder(tmp_path / "orylunex.db")
    (folder.path / models.LANGUAGES["vi"].model.name).write_bytes(b"cut")
    assert folder.languages() == []


def test_speech_is_off_unless_it_is_asked_for():
    assert not config.speech({})
    assert config.speech({"ORYLUNEX_SPEECH": "1"})
