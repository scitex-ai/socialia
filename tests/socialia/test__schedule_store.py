"""Owning decoder controls; public mutation/file-preservation cases are separate."""

import json
import multiprocessing
from pathlib import Path

import pytest

from socialia._schedule_store import _decode_schedule, schedule_transaction


@pytest.mark.parametrize("text,key", [
    ('[{"id":"first","id":"last"}]', "id"),
    ('[{"id":"first","i\\u0064":"last"}]', "id"),
    ('[{"status":"cancelled","status":"cancelled"}]', "status"),
    ('[{"extension":{"key":1,"key":2}}]', "key"),
])
def test_duplicate_field_error_identifies_source_and_decoded_key(text, key):
    # Arrange
    source = Path("owned.json")
    error = None
    # Act
    try:
        _decode_schedule(text, source=source)
    except ValueError as caught:
        error = str(caught)
    # Assert
    assert error == f"Schedule file {source} contains duplicate object key {key!r}"


@pytest.mark.parametrize("text,expected", [
    ("[]", []),
    ('[{"key":1},{"key":2}]', [{"key": 1}, {"key": 2}]),
    ('[{"extension":{"key":1}},{"extension":{"key":2}}]',
     [{"extension": {"key": 1}}, {"extension": {"key": 2}}]),
])
def test_distinct_objects_keep_their_independent_key_spaces(text, expected):
    # Arrange
    source = Path("owned.json")
    # Act
    result = _decode_schedule(text, source=source)
    # Assert
    assert result == expected


def test_malformed_json_error_identifies_source_file():
    # Arrange
    source = Path("owned.json")
    error = None
    # Act
    try:
        _decode_schedule("not JSON", source=source)
    except ValueError as caught:
        error = str(caught)
    # Assert
    assert str(error).startswith(f"Schedule file {source} is not valid JSON: ")


def _append_one(args):
    path, index = args
    with schedule_transaction(Path(path)) as jobs:
        jobs.append({"id": f"job-{index}", "status": "pending"})


def test_concurrent_writers_keep_every_job(tmp_path):
    # Arrange
    path = tmp_path / "scheduled.json"
    work = [(str(path), i) for i in range(8)]
    # Act
    with multiprocessing.get_context("fork").Pool(8) as pool:
        pool.map(_append_one, work)
    # Assert
    assert sorted(j["id"] for j in json.loads(path.read_text())) == sorted(
        f"job-{i}" for i in range(8)
    )


def test_error_inside_transaction_leaves_file_unchanged(tmp_path):
    # Arrange
    path = tmp_path / "scheduled.json"
    path.write_text('[{"id": "kept", "status": "pending"}]')
    before = path.read_bytes()
    error = None
    # Act
    try:
        with schedule_transaction(path) as jobs:
            jobs.clear()
            raise RuntimeError("stop")
    except RuntimeError as caught:
        error = caught
    # Assert
    assert (isinstance(error, RuntimeError), path.read_bytes()) == (True, before)

