"""Record and check media attachments for scheduled posts."""

import hashlib
from pathlib import Path


MEDIA_KWARGS = {
    "twitter": ("image",),
    "youtube": ("video_path", "thumbnail_path"),
}
"""Which media files each platform's scheduled post may carry."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _record_media(platform: str, media: dict) -> list:
    """Return the media entries of a planned post; raise ValueError if not usable."""
    allowed = MEDIA_KWARGS.get(platform, ())
    entries = []
    for role, value in media.items():
        if value is None:
            continue
        if role not in allowed:
            raise ValueError(f"A scheduled {platform} post cannot carry {role}")
        path = Path(value).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"Media file not found: {path}")
        entries.append({"role": role, "path": str(path), "sha256": _sha256(path)})
    return entries


def _media_problem(job: dict):
    """Return why the planned media cannot be posted, or None if all match."""
    for entry in job.get("media", []):
        path = Path(entry["path"])
        if not path.is_file():
            return f"Media file is missing: {path}. Not posted."
        if _sha256(path) != entry["sha256"]:
            return f"Media file changed since it was scheduled: {path}. Not posted."
    return None
