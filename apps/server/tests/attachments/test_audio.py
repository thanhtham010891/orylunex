from contextlib import suppress

import pytest
from signing import make_app, signed_in
from sounds import FRAME, MP3, OPUS, SKELETON, THEORA, WAV, WEBM, box, element, m4a, ogg, page, webm

from orylunex.attachments.audio import MAX_PARTS
from orylunex.attachments.checks import (
    SizeLimits,
    UnsupportedFileError,
    detect_content_type,
)

MB = 1024 * 1024
TAG = b"ID3\x04\0\0\0\x04\x22\x70"  # of 70,000 bytes
TAG_2 = b"ID3\x04\0\0\0\0\0\0"
SOUND_TRACK = box(b"mdia", box(b"hdlr", bytes(8) + b"soun"))
LARGE_BOX = b"\0\0\0\x01mdat" + (20).to_bytes(8) + b"data"  # its size does not fit in 4 bytes


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("a.webm", WEBM, "audio/webm"),
        ("a.WEBM", webm(2, size=-1), "audio/webm"),  # as a browser records it
        ("a.ogg", ogg(OPUS), "audio/ogg"),
        ("a.ogg", ogg(SKELETON, b"\x01vorbis"), "audio/ogg"),
        ("a.m4a", m4a(b"soun"), "audio/mp4"),
        ("a.m4a", m4a(b"soun", b"text", before=box(b"mdat", b"data")), "audio/mp4"),  # the tracks at the end
        ("a.m4a", m4a(b"soun", before=LARGE_BOX), "audio/mp4"),
        ("a.mp3", MP3, "audio/mpeg"),
        ("a.mp3", b"ID3\x04\0\0\0\0\x01\0" + bytes(128) + b"\xff\0" + MP3, "audio/mpeg"),
        ("a.mp3", (b"\xff\xf3\x40\xc0" + bytes(100)) * 3, "audio/mpeg"),  # MPEG 2
        ("a.mp3", FRAME[200:] + MP3, "audio/mpeg"),  # cut out of a longer one
        ("a.mp3", TAG + b"\xff" * 70_000 + TAG_2 + MP3, "audio/mpeg"),  # two tags, one with a large picture
        ("a.wav", WAV, "audio/wav"),
    ],
)
def test_sound_is_told_from_its_content(name, data, expected):
    assert detect_content_type(name, data) == expected


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("video.webm", webm(1, 2)),
        ("silent.webm", webm(1)),
        ("other.webm", webm(2, doc_type=b"matroska")),
        ("empty.webm", webm()),
        ("video.ogg", ogg(OPUS, THEORA)),
        ("video.ogg", ogg(THEORA, OPUS)),
        ("index.ogg", ogg(SKELETON)),
        ("video.m4a", m4a(b"soun", b"vide")),
        ("empty.m4a", m4a()),
        ("a.mp3", b"ID3\x04\0\0\0\0\0\0<html>"),
        ("a.mp3", b"\0" * 70_000 + MP3),
        ("a.mp3", FRAME * 2 + b"<html>"),
        ("a.mp3", b"RIFF\0\0\0\0AVI " + MP3),
        ("a.mp3", b"\xff\xfb\x00\x00" * 200),  # no bit rate
        ("a.mp3", WAV),
        ("a.wav", MP3),
        ("a.webm", ogg(OPUS)),
        ("a.txt", WAV),
        ("a.png", WEBM),
        ("a.mp4", m4a(b"soun")),
    ],
)
def test_a_video_or_another_content_is_refused(name, data):
    with pytest.raises(UnsupportedFileError):
        detect_content_type(name, data)


@pytest.mark.parametrize(
    ("name", "data"), [("a.webm", WEBM), ("a.ogg", ogg(OPUS)), ("a.m4a", m4a(b"soun")), ("a.mp3", MP3), ("a.wav", WAV)]
)
def test_a_file_cut_anywhere_is_accepted_or_refused_and_breaks_nothing(name, data):
    for end in range(len(data)):
        with suppress(UnsupportedFileError):
            detect_content_type(name, data[:end])


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.m4a", m4a(b"soun", before=box(b"free") * MAX_PARTS)),
        ("a.webm", element("1a45dfa3", element("4282", b"webm")) + element("18538067", b"\xec\x80" * (MAX_PARTS + 1))),
        # Fewer at each level, more in all.
        ("a.m4a", box(b"ftyp") + box(b"moov", box(b"trak", box(b"free") * 200 + SOUND_TRACK) * 100)),
        ("a.mp3", TAG_2 * MAX_PARTS + MP3),
        ("a.ogg", b"".join([page(OPUS)] * (MAX_PARTS + 1))),
    ],
)
def test_a_file_of_endless_parts_is_not_read_to_its_end(name, data):
    with pytest.raises(UnsupportedFileError):
        detect_content_type(name, data)


def test_only_sound_may_be_larger_than_the_other_files(client, add_task):
    task = add_task(client)["id"]

    def sent(name, data):
        answer = client.post(f"/api/tasks/{task}/attachments", files={"file": (name, data)})
        return answer.status_code, answer.json().get("size", answer.json().get("detail"))

    # The space after the name is dropped when it is stored: the whole file is kept all the same.
    assert sent("talk.wav ", WAV.ljust(SizeLimits.audio, b"\0")) == (201, SizeLimits.audio)
    assert sent("talk.wav", WAV.ljust(SizeLimits.audio + 1, b"\0")) == (413, "File is larger than 50 MB")
    assert sent("talk.pdf", b"%PDF-".ljust(SizeLimits.file + 1, b"0")) == (413, "File is larger than 10 MB")
    assert sent("talk.pdf", b"%PDF-".ljust(SizeLimits.audio + 1024 * 1024, b"0")) == (
        413,
        "The request body is too large",
    )


def test_how_large_a_file_may_be_is_a_setting(tmp_path, static_dir, monkeypatch, add_task):
    monkeypatch.setenv("ORYLUNEX_MAX_ATTACHMENT_MB", "2")
    monkeypatch.setenv("ORYLUNEX_MAX_AUDIO_MB", "1")
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir)
    with signed_in(app, headers={"X-Requested-With": "test"}) as client:
        assert client.get("/api/attachment-limits").json() == {"file": 2 * MB, "audio": MB}
        task = add_task(client)["id"]

        def sent(name, data):
            return client.post(f"/api/tasks/{task}/attachments", files={"file": (name, data)}).status_code

        assert sent("talk.wav", WAV.ljust(MB + 1, b"\0")) == 413
        assert [sent("plan.pdf", b"%PDF-".ljust(size, b"0")) for size in (2 * MB, 2 * MB + 1)] == [201, 413]
