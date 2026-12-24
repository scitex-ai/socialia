"""A scheduled post keeps its media; a missing or changed file stops the post.

Every test uses its own schedule and media files; nothing is sent to a platform.
"""

import hashlib
import json
from datetime import datetime, timedelta

from socialia.scheduler import run_due_jobs, schedule_post


def _image(tmp_path, data=b"\x89PNG not a real image"):
    path = tmp_path / "figure.png"
    path.write_bytes(data)
    return path


def _stored(path):
    return json.loads(path.read_text())


def test_scheduled_image_is_stored_with_its_checksum(tmp_path):
    # Arrange
    image = _image(tmp_path)
    schedule = tmp_path / "scheduled.json"
    # Act
    schedule_post("twitter", "text", "+1h", schedule_file=schedule, media={"image": image})
    # Assert
    assert _stored(schedule)[0]["media"] == [
        {"role": "image", "path": str(image.resolve()),
         "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
    ]


def test_scheduling_a_missing_file_is_refused(tmp_path):
    # Arrange
    schedule = tmp_path / "scheduled.json"
    # Act
    result = schedule_post("twitter", "text", "+1h", schedule_file=schedule,
                           media={"image": tmp_path / "absent.png"})
    # Assert
    assert result["success"] is False


def test_refused_schedule_writes_no_job(tmp_path):
    # Arrange
    schedule = tmp_path / "scheduled.json"
    # Act
    schedule_post("twitter", "text", "+1h", schedule_file=schedule,
                  media={"image": tmp_path / "absent.png"})
    # Assert
    assert not schedule.exists()


def test_media_the_platform_cannot_carry_is_refused(tmp_path):
    # Arrange
    image = _image(tmp_path)
    # Act
    result = schedule_post("linkedin", "text", "+1h",
                           schedule_file=tmp_path / "scheduled.json", media={"image": image})
    # Assert
    assert result["success"] is False


def _due_job_with(tmp_path, image):
    entry = {"role": "image", "path": str(image),
             "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
    job = {"id": "media-1", "platform": "twitter", "text": "not dispatched",
           "scheduled_for": (datetime.now() - timedelta(minutes=5)).isoformat(),
           "status": "pending", "kwargs": {}, "media": [entry]}
    schedule = tmp_path / "scheduled.json"
    schedule.write_text(json.dumps([job]))
    return schedule


def test_changed_media_file_stops_the_post(tmp_path):
    # Arrange
    image = _image(tmp_path)
    schedule = _due_job_with(tmp_path, image)
    image.write_bytes(b"a different figure")
    # Act
    run_due_jobs(schedule_file=schedule)
    # Assert
    assert _stored(schedule)[0]["status"] == "failed"


def test_missing_media_file_stops_the_post_with_the_reason(tmp_path):
    # Arrange
    image = _image(tmp_path)
    schedule = _due_job_with(tmp_path, image)
    image.unlink()
    # Act
    run_due_jobs(schedule_file=schedule)
    # Assert
    assert _stored(schedule)[0]["error"].startswith("Media file is missing")
