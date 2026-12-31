"""X media upload uses the v2 addresses; checked against recorded answers.

The recorded answers follow the examples at docs.x.com/x-api/media (2026-12-25).
A small session object replays them and keeps every request; nothing leaves
the machine, and no key is used.
"""

import json

from socialia._twitter_media import upload_media, upload_video

MEDIA_ID = "1880028106020515840"


class _Answer:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self.text = json.dumps(body)
        self._body = body

    def json(self):
        return self._body


class _RecordedSession:
    """Replays recorded X answers in order and keeps the requests it was sent."""

    def __init__(self, answers):
        self._answers = list(answers)
        self.requests = []

    def post(self, url, **kwargs):
        self.requests.append(("POST", url, kwargs))
        return self._answers.pop(0)

    def get(self, url, **kwargs):
        self.requests.append(("GET", url, kwargs))
        return self._answers.pop(0)


_INIT = _Answer(200, {"data": {"id": MEDIA_ID, "media_key": "7_" + MEDIA_ID,
                               "expires_after_secs": 86400}})
_APPEND = _Answer(204, {})
_FINALIZE_PENDING = _Answer(200, {"data": {"id": MEDIA_ID, "processing_info":
                                           {"state": "pending", "check_after_secs": 1}}})
_STATUS_DONE = _Answer(200, {"data": {"id": MEDIA_ID, "processing_info":
                                      {"state": "succeeded"}}})


def _video(tmp_path, size=10):
    path = tmp_path / "film.mp4"
    path.write_bytes(b"v" * size)
    return path


def _upload_film(tmp_path, answers, size=10):
    session = _RecordedSession(answers)
    result = upload_video(session, str(_video(tmp_path, size)), chunk_size=4, sleep=lambda s: None)
    return session, result


def test_video_upload_uses_the_v2_addresses_in_order(tmp_path):
    # Arrange
    answers = [_INIT, _APPEND, _APPEND, _APPEND, _FINALIZE_PENDING, _STATUS_DONE]
    # Act
    session, _ = _upload_film(tmp_path, answers)
    # Assert
    assert [(m, u) for m, u, _ in session.requests] == [
        ("POST", "https://api.x.com/2/media/upload/initialize"),
        ("POST", f"https://api.x.com/2/media/upload/{MEDIA_ID}/append"),
        ("POST", f"https://api.x.com/2/media/upload/{MEDIA_ID}/append"),
        ("POST", f"https://api.x.com/2/media/upload/{MEDIA_ID}/append"),
        ("POST", f"https://api.x.com/2/media/upload/{MEDIA_ID}/finalize"),
        ("GET", "https://api.x.com/2/media/upload"),
    ]


def test_initialize_sends_a_json_body(tmp_path):
    # Arrange
    answers = [_INIT, _APPEND, _APPEND, _APPEND, _FINALIZE_PENDING, _STATUS_DONE]
    # Act
    session, _ = _upload_film(tmp_path, answers)
    # Assert
    assert session.requests[0][2] == {"json": {"media_type": "video/mp4", "total_bytes": 10,
                                               "media_category": "tweet_video"}}


def test_segments_are_numbered_from_zero(tmp_path):
    # Arrange
    answers = [_INIT, _APPEND, _APPEND, _APPEND, _FINALIZE_PENDING, _STATUS_DONE]
    # Act
    session, _ = _upload_film(tmp_path, answers)
    # Assert
    assert [r[2]["data"]["segment_index"] for r in session.requests[1:4]] == [0, 1, 2]


def test_succeeded_video_returns_the_media_id(tmp_path):
    # Arrange
    answers = [_INIT, _APPEND, _APPEND, _APPEND, _FINALIZE_PENDING, _STATUS_DONE]
    # Act
    _, result = _upload_film(tmp_path, answers)
    # Assert
    assert result == {"success": True, "media_id": MEDIA_ID}


def test_failed_processing_is_reported(tmp_path):
    # Arrange
    failed = _Answer(200, {"data": {"processing_info": {"state": "failed",
                                                        "error": {"message": "bad codec"}}}})
    answers = [_INIT, _APPEND, _APPEND, _APPEND, _FINALIZE_PENDING, failed]
    # Act
    _, result = _upload_film(tmp_path, answers)
    # Assert
    assert result == {"success": False, "error": "Video processing failed: bad codec"}


def test_rejected_initialize_stops_before_any_segment(tmp_path):
    # Arrange
    answers = [_Answer(403, {"title": "Forbidden"})]
    # Act
    session, result = _upload_film(tmp_path, answers)
    # Assert
    assert (len(session.requests), result["success"]) == (1, False)


def test_image_upload_uses_the_v2_address(tmp_path):
    # Arrange
    image = tmp_path / "figure.png"
    image.write_bytes(b"\x89PNG")
    session = _RecordedSession([_Answer(200, {"data": {"id": MEDIA_ID}})])
    # Act
    upload_media(session, str(image))
    # Assert
    assert session.requests[0][1] == "https://api.x.com/2/media/upload"


def test_image_upload_returns_the_media_id(tmp_path):
    # Arrange
    image = tmp_path / "figure.png"
    image.write_bytes(b"\x89PNG")
    session = _RecordedSession([_Answer(200, {"data": {"id": MEDIA_ID}})])
    # Act
    result = upload_media(session, str(image))
    # Assert
    assert result == {"success": True, "media_id": MEDIA_ID}
