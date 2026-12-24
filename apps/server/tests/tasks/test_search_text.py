"""Keyword search reads text folded when it was written: it never runs Python on each task it looks at."""

from orylunex.core import sqlfuncs
from orylunex.core.db import Database
from orylunex.services import build_services
from orylunex.tasks.models import TaskSearch


def test_a_keyword_search_folds_no_text_per_task(monkeypatch, clock, tmp_path):
    calls = []
    fold = sqlfuncs._search_key
    monkeypatch.setattr(sqlfuncs, "_search_key", lambda value: calls.append(value) or fold(value))
    database = Database(":memory:")
    services = build_services(database, tmp_path / "files", clock=clock)
    for i in range(5):
        services.tasks.add(f"Task {i}", description="Một KẾ hoạch dài " * 100)
    calls.clear()

    found = services.task_queries.query(TaskSearch(q="kế hoạch"))
    total = services.task_queries.count(TaskSearch(q="kế hoạch"))

    assert len(found) == total == 5
    assert calls == []
    database.close()


def test_the_folded_text_follows_each_change(service, queries):
    task = service.add("Đi CHỢ", description="Mua RAU")
    assert queries.count(TaskSearch(q="rau")) == 1
    service.update(task.id, expected_version=1, title="Nấu ăn", description="Rửa bát")

    assert queries.count(TaskSearch(q="chợ")) == 0
    assert queries.count(TaskSearch(q="rau")) == 0
    assert queries.count(TaskSearch(q="nấu")) == 1
    assert queries.count(TaskSearch(q="BÁT")) == 1
