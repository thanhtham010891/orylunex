"""The file of what the runner remembers."""

from orylunex.runner.state import State, Store


def test_it_is_written_only_when_something_changed(tmp_path):
    store, state = Store(tmp_path), State()
    store.save(state)
    first = store.file.stat().st_ino
    store.save(state)
    assert store.file.stat().st_ino == first
    state.base = "a"
    store.save(state)
    assert store.file.stat().st_ino != first and store.load()[0].base == "a"
    store.file.unlink()
    store.save(state)
    assert store.load()[0].base == "a"
