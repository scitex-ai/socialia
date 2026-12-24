"""Twitter media upload functionality (images and videos)."""

import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from requests_oauthlib import OAuth1Session

# Media type mappings
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
}

# Video extensions that require chunked upload
VIDEO_EXTENSIONS = {".mp4", ".mov"}

# X API v2 media upload (docs.x.com/x-api/media, checked 2026-12-25). The v1.1
# address upload.twitter.com/1.1/media/upload.json and the command=INIT/APPEND/
# FINALIZE form of POST /2/media/upload are the old protocol.
MEDIA_UPLOAD_ENDPOINT = "https://api.x.com/2/media/upload"
MEDIA_INIT_ENDPOINT = "https://api.x.com/2/media/upload/initialize"
MEDIA_APPEND_ENDPOINT = "https://api.x.com/2/media/upload/{media_id}/append"
MEDIA_FINALIZE_ENDPOINT = "https://api.x.com/2/media/upload/{media_id}/finalize"

OK = (200, 201, 202, 204)


def _fail(step: str, response) -> dict:
    return {"success": False, "error": f"{step} failed: {response.status_code}: {response.text}"}


def upload_media(oauth: "OAuth1Session", file_path: str) -> dict:
    """
    Upload a media file to X (auto-detects image vs video).

    Args:
        oauth: Authenticated OAuth1Session
        file_path: Path to media file (jpg, png, gif, webp, mp4, mov)

    Returns:
        dict with 'success', 'media_id' or 'error'
    """
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"File not found: {file_path}"}

    ext = path.suffix.lower()
    if ext not in MEDIA_TYPES:
        return {
            "success": False,
            "error": f"Unsupported file type: {ext}. Supported: {list(MEDIA_TYPES.keys())}",
        }

    if ext in VIDEO_EXTENSIONS:
        return upload_video(oauth, file_path)

    # One request for images: raw bytes in a multipart body.
    response = oauth.post(
        MEDIA_UPLOAD_ENDPOINT,
        data={"media_category": "tweet_image", "media_type": MEDIA_TYPES[ext]},
        files={"media": path.read_bytes()},
    )
    if response.status_code not in OK:
        return _fail("Upload", response)
    return {"success": True, "media_id": response.json()["data"]["id"]}


def upload_video(
    oauth: "OAuth1Session",
    file_path: str,
    chunk_size: int = 4 * 1024 * 1024,
    sleep=time.sleep,
) -> dict:
    """
    Upload a video to X with the v2 chunked flow.

    initialize -> append (segments from 0) -> finalize -> status until succeeded.

    Args:
        oauth: Authenticated OAuth1Session
        file_path: Path to video file (mp4, mov)
        chunk_size: Segment size in bytes (default 4 MB; X allows up to 8 MB)
        sleep: Wait function between status checks (tests pass a no-op)

    Returns:
        dict with 'success', 'media_id' or 'error'
    """
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"File not found: {file_path}"}

    media_type = MEDIA_TYPES.get(path.suffix.lower(), "video/mp4")
    response = oauth.post(
        MEDIA_INIT_ENDPOINT,
        json={
            "media_type": media_type,
            "total_bytes": path.stat().st_size,
            "media_category": "tweet_video",
        },
    )
    if response.status_code not in OK:
        return _fail("INIT", response)
    media_id = response.json()["data"]["id"]

    with open(path, "rb") as f:
        segment_index = 0
        while chunk := f.read(chunk_size):
            response = oauth.post(
                MEDIA_APPEND_ENDPOINT.format(media_id=media_id),
                data={"segment_index": segment_index},
                files={"media": chunk},
            )
            if response.status_code not in OK:
                return _fail(f"APPEND segment {segment_index}", response)
            segment_index += 1

    response = oauth.post(MEDIA_FINALIZE_ENDPOINT.format(media_id=media_id))
    if response.status_code not in OK:
        return _fail("FINALIZE", response)

    processing = response.json().get("data", {}).get("processing_info")
    while processing and processing.get("state") in ("pending", "in_progress"):
        sleep(processing.get("check_after_secs", 5))
        response = oauth.get(
            MEDIA_UPLOAD_ENDPOINT, params={"command": "STATUS", "media_id": media_id}
        )
        if response.status_code != 200:
            return _fail("STATUS", response)
        processing = response.json().get("data", {}).get("processing_info", {})

    if processing and processing.get("state") == "failed":
        message = processing.get("error", {}).get("message", "Unknown error")
        return {"success": False, "error": f"Video processing failed: {message}"}

    return {"success": True, "media_id": media_id}
