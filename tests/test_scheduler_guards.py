"""Guards: grow jobs are refused, jobs overdue by more than a day wait for a person.

Every test uses its own schedule file; no job is dispatched to a platform.
"""

import json
from datetime import datetime, timedelta

from click.testing import CliRunner

from socialia.cli._click_cli import main_group
from socialia.scheduler import (
    GROW_REFUSED,
    cancel_scheduled,
    release_job,
    run_due_jobs,
    schedule_grow,
)


def _store(tmp_path, *jobs):
    path = tmp_path / "scheduled.json"
    path.write_text(json.dumps(list(jobs)))
    return path


def _status(path, job_id):
    return {j["id"]: j for j in json.loads(path.read_text())}[job_id]["status"]


def _ago(**delta):
    return (datetime.now() - timedelta(**delta)).isoformat()


def test_cancel_held_job_by_id_prefix(tmp_path):
    # Arrange
    path = _store(tmp_path, {"id": "held-1", "status": "held"})
    # Act
    cancel_scheduled("held", schedule_file=path)
    # Assert
    assert _status(path, "held-1") == "cancelled"


def test_schedule_grow_is_refused_with_the_reason():
    # Arrange
    query = "test"
    # Act
    result = schedule_grow("twitter", query, "+1h", repeat_interval="+1h")
    # Assert
    assert result == {"success": False, "error": GROW_REFUSED}


def test_pending_grow_job_is_marked_refused_instead_of_run(tmp_path):
    # Arrange
    grow = {"id": "grow-1", "type": "grow", "platform": "twitter", "query": "test",
            "scheduled_for": _ago(minutes=5), "status": "pending", "repeat_interval": "+1h"}
    path = _store(tmp_path, grow)
    # Act
    run_due_jobs(schedule_file=path)
    # Assert
    assert _status(path, "grow-1") == "refused"


def test_refused_grow_job_is_not_repeated(tmp_path):
    # Arrange
    grow = {"id": "grow-1", "type": "grow", "platform": "twitter", "query": "test",
            "scheduled_for": _ago(minutes=5), "status": "pending", "repeat_interval": "+1h"}
    path = _store(tmp_path, grow)
    # Act
    run_due_jobs(schedule_file=path)
    # Assert
    assert len(json.loads(path.read_text())) == 1


def test_post_overdue_by_more_than_a_day_is_held(tmp_path):
    # Arrange
    post = {"id": "late-1", "platform": "twitter", "text": "not dispatched",
            "scheduled_for": _ago(days=2), "status": "pending"}
    path = _store(tmp_path, post)
    # Act
    run_due_jobs(schedule_file=path)
    # Assert
    assert _status(path, "late-1") == "held"


def test_held_post_is_reported_as_held(tmp_path):
    # Arrange
    post = {"id": "late-1", "platform": "twitter", "text": "not dispatched",
            "scheduled_for": _ago(days=2), "status": "pending"}
    path = _store(tmp_path, post)
    # Act
    results = run_due_jobs(schedule_file=path)
    # Assert
    assert [(r["job_id"], r["held"]) for r in results] == [("late-1", True)]


def test_release_makes_a_held_job_pending_again(tmp_path):
    # Arrange
    post = {"id": "late-1", "platform": "twitter", "text": "not dispatched",
            "scheduled_for": _ago(days=2), "status": "held", "held_reason": "overdue"}
    path = _store(tmp_path, post)
    # Act
    release_job("late-1", schedule_file=path)
    # Assert
    assert _status(path, "late-1") == "pending"


def test_release_refuses_a_job_that_is_not_held(tmp_path):
    # Arrange
    post = {"id": "done-1", "platform": "twitter", "text": "x",
            "scheduled_for": _ago(days=2), "status": "completed"}
    path = _store(tmp_path, post)
    # Act
    result = release_job("done-1", schedule_file=path)
    # Assert
    assert result["success"] is False


def test_cli_release_requires_yes():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main_group, ["schedule", "release", "late-1"])
    # Assert
    assert result.exit_code == 2
