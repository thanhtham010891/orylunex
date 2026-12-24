"""An agent reads the text files of a task and attaches its own."""

import pytest

from orylunex.assistant.toolbox import ToolError

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def test_an_agent_attaches_a_report_and_reads_it_back(services, add, agent, monkeypatch):
    monkeypatch.setattr("orylunex.assistant.files.MAX_READ", 4)
    task = add("Test the API")
    added = agent("attach_text", id=task.id, filename="report.md", content="# 3 passed")["attachment"]
    assert (added["filename"], added["type"], added["size"], added["readable"]) == (
        "report.md",
        "text/markdown",
        10,
        True,
    )
    listed = agent("get_task", id=task.id)
    assert [a["id"] for a in listed["attachments"]] == [added["id"]]
    assert listed["history"][0]["type"] == "attachment_added"
    assert listed["history"][0]["by"] == {"id": agent.agent.id, "name": "dev-bot"}

    first = agent("read_attachment", task=task.id, attachment=added["id"])
    assert (first["text"], first["next_offset"], first["characters"]) == ("# 3 ", 4, 10)
    rest = agent("read_attachment", task=task.id, attachment=added["id"], offset=8)
    assert (rest["text"], "next_offset" in rest) == ("ed", False)


def test_only_text_files_are_read(services, add, agent):
    task = add("Design")
    image = services.attachments.add(task.stored_id, "mock.png", PNG)
    assert agent("get_task", id=task.id)["attachments"][0].get("readable") is None
    with pytest.raises(ToolError, match="only text files can be read here"):
        agent("read_attachment", task=task.id, attachment=image.id)
    other = add("Other")
    with pytest.raises(ToolError, match=f"Attachment {image.id} not found"):
        agent("read_attachment", task=other.id, attachment=image.id)


@pytest.mark.parametrize(
    ("filename", "content", "refused"),
    [
        ("shot.png", "x", "attaches text files only"),
        ("page.html", "<b>x</b>", "attaches text files only"),
        ("noext", "x", "attaches text files only"),
        ("data.json", "{not json", "not valid JSON"),
        ("log.txt", "a\x00b", "binary data"),
        ("big.txt", "x" * (1024 * 1024 + 1), "at most 1,048,576"),
    ],
)
def test_what_an_agent_cannot_attach(services, add, agent, stored, filename, content, refused):
    task = add("T")
    before = stored()
    with pytest.raises(ToolError, match=refused):
        agent("attach_text", id=task.id, filename=filename, content=content)
    assert stored() == before
    assert services.attachments.list(task.stored_id) == []


def test_the_limits_of_the_web_hold_for_an_agent(services, add, agent, monkeypatch):
    monkeypatch.setattr("orylunex.attachments.service.MAX_ATTACHMENTS_PER_TASK", 1)
    task = add("T")
    agent("attach_text", id=task.id, filename="a.txt", content="a")
    with pytest.raises(ToolError, match=r"Nothing was changed\. task \d+: A task can have at most 1 attachments"):
        agent("attach_text", id=task.id, filename="b.txt", content="b")


def test_an_agent_reaches_the_files_of_its_projects_only(services, add, connect):
    in_a = add("In A")
    in_b = services.tasks.add("In B", project_id=services.projects.add("B").id)
    note = services.attachments.add(in_b.stored_id, "note.txt", b"secret plan")
    tester = connect("tester")
    assert tester("attach_text", id=in_a.id, filename="ok.txt", content="ok")["attachment"]["filename"] == "ok.txt"
    with pytest.raises(ToolError, match=f"^Task {in_b.id} not found$"):
        tester("read_attachment", task=in_b.id, attachment=note.id)
    with pytest.raises(ToolError, match=f"Task {in_b.id} not found"):
        tester("attach_text", id=in_b.id, filename="x.txt", content="x")
    # The attachment of an outside task, named with a member task, is not found either.
    with pytest.raises(ToolError, match=f"^Attachment {note.id} not found$"):
        tester("read_attachment", task=in_a.id, attachment=note.id)


def test_a_viewer_reads_but_does_not_attach(services, add, ask):
    task = add("T")
    note = services.attachments.add(task.stored_id, "note.txt", b"hello")
    reader = ask
    assert reader("read_attachment", task=task.id, attachment=note.id)["text"] == "hello"
    with pytest.raises(ToolError, match="There is no tool named attach_text"):
        reader("attach_text", id=task.id, filename="x.txt", content="x")


def files_on_disk(services):
    root = services.attachments._store.root
    return sorted(p.name for p in root.rglob("*") if p.is_file()) if root.exists() else []


def test_the_file_is_written_before_the_write_lock_is_taken(db, add, agent, monkeypatch):
    """No file I/O while the other connections wait for the lock."""
    from orylunex.attachments.storage import FileStore

    seen = []
    real = FileStore.save

    def save(self, data):
        seen.append(db._conn.in_transaction)
        return real(self, data)

    monkeypatch.setattr(FileStore, "save", save)
    task = add("T")
    agent("attach_text", id=task.id, filename="log.txt", content="ok")
    assert seen == [False]


def test_a_call_that_fails_after_the_file_was_attached_leaves_no_file(services, add, agent, monkeypatch):
    task = add("T")

    def broken(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr("orylunex.assistant.files.attachment_view", broken)
    with pytest.raises(ToolError, match="nothing was changed"):
        agent("attach_text", id=task.id, filename="log.txt", content="ok")
    assert services.attachments.list(task.stored_id) == []
    assert files_on_disk(services) == []


def test_a_refused_file_leaves_nothing_on_disk(services, add, agent):
    mine = add("Mine")
    in_b = services.tasks.add("In B", project_id=services.projects.add("B").id)
    with pytest.raises(ToolError, match="not valid JSON"):
        agent("attach_text", id=mine.id, filename="x.json", content="{")
    with pytest.raises(ToolError, match=f"Task {in_b.id} not found"):
        agent("attach_text", id=in_b.id, filename="x.txt", content="x")
    assert files_on_disk(services) == []


def test_the_limit_of_all_files_refuses_an_agent(services, add, connect):
    task = add("T")
    with pytest.raises(ToolError, match="Orylunex has no room for this file: ask a person"):
        connect("developer", max_files_bytes=3)("attach_text", id=task.id, filename="a.txt", content="four")
    assert files_on_disk(services) == []


def test_offsets_count_the_characters_of_the_text_without_its_byte_order_mark(services, add, agent, monkeypatch):
    monkeypatch.setattr("orylunex.assistant.files.MAX_READ", 3)
    task = add("T")
    note = services.attachments.add(task.stored_id, "note.md", "﻿Sư phụ ơi".encode())
    first = agent("read_attachment", task=task.id, attachment=note.id)
    assert (first["text"], first["next_offset"], first["characters"]) == ("Sư ", 3, 9)
    assert agent("read_attachment", task=task.id, attachment=note.id, offset=6)["text"] == " ơi"


def test_a_file_read_in_parts_is_read_from_disk_once(services, add, agent, monkeypatch):
    from orylunex.attachments.storage import FileStore

    monkeypatch.setattr("orylunex.assistant.files.MAX_READ", 2)
    task = add("T")
    note = services.attachments.add(task.stored_id, "note.txt", b"abcdef")
    reads = []
    real = FileStore.read
    monkeypatch.setattr(FileStore, "read", lambda self, key: reads.append(key) or real(self, key))
    parts = [agent("read_attachment", task=task.id, attachment=note.id, offset=o)["text"] for o in (0, 2, 4)]
    assert (parts, len(reads)) == (["ab", "cd", "ef"], 1)
