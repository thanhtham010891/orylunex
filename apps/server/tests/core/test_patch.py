"""What every partial update checks before it reads a value."""

from dataclasses import dataclass

import pytest

from orylunex.core.errors import InvalidError, VersionConflictError
from orylunex.core.patch import check_fields, expect_version


@dataclass(frozen=True)
class Thing:
    version: int


def test_an_update_names_at_least_one_field_and_only_those_allowed():
    check_fields({"a": None}, {"a", "b"})
    with pytest.raises(InvalidError, match=r"^No fields to update$"):
        check_fields({}, {"a"})
    with pytest.raises(InvalidError, match=r"^Unknown field\(s\): x, y$"):
        check_fields({"y": 1, "a": 1, "x": 1}, {"a"})


def test_an_update_of_an_older_version_is_refused_with_the_object_as_it_is_now():
    now = Thing(version=3)
    expect_version(now, 3, "Thing 1")
    expect_version(now, None, "Thing 1")  # the caller gave no version
    with pytest.raises(VersionConflictError, match=r"^Thing 1 was changed by someone else$") as refused:
        expect_version(now, 2, "Thing 1")
    assert refused.value.current is now
