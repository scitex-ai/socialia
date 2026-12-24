#!/usr/bin/env python3
"""Scheduler for delayed/scheduled posts."""

import hashlib
import random
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import click

from ._paths import get_schedule_file as _get_schedule_file
from ._schedule_store import _decode_schedule, _write_atomic, schedule_transaction

SCHEDULE_FILE: Path = _get_schedule_file()
"""Path to the scheduled-jobs JSON file (under ``~/.scitex/socialia/runtime/``).

Tests may override this at the module level for isolation — see
``_resolve_schedule_file``.
"""


GROW_REFUSED = (
    "Grow jobs cannot be scheduled or repeated: following accounts automatically "
    "goes against X's automation rules. Follow people one by one with "
    "'socialia grow twitter follow-user <name>'."
)
"""Reason given whenever a scheduled or repeating grow job is refused."""

OVERDUE_LIMIT = timedelta(days=1)
"""A pending job overdue by more than this is held for a person, not run."""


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


def _resolve_schedule_file(schedule_file=None) -> Path:
    """Resolve the schedule-file path used by a public API call.

    Production callers leave ``schedule_file=None`` and we use the
    module-level ``SCHEDULE_FILE`` (under ``~/.scitex/socialia/runtime/``).
    Tests pass an explicit ``tmp_path`` so they don't mutate the user's home.
    """
    return Path(schedule_file) if schedule_file is not None else SCHEDULE_FILE


def add_human_fluctuation(
    dt: datetime,
    max_minutes: int = 15,
    bias: str = "none",
) -> datetime:
    """
    Add random fluctuation to a datetime for more human-like timing.

    Avoids bot detection by making scheduled times appear natural.

    Args:
        dt: Original datetime
        max_minutes: Maximum fluctuation in minutes (default: ±15)
        bias: "early" (negative), "late" (positive), or "none" (both)

    Returns:
        datetime with random offset applied
    """
    if bias == "early":
        offset = -random.randint(0, max_minutes)
    elif bias == "late":
        offset = random.randint(0, max_minutes)
    else:  # "none" - both directions
        offset = random.randint(-max_minutes, max_minutes)

    return dt + timedelta(minutes=offset)


def _ensure_schedule_file(schedule_file=None):
    """Ensure schedule directory and file exist."""
    sf = _resolve_schedule_file(schedule_file)
    sf.parent.mkdir(parents=True, exist_ok=True)
    if not sf.exists():
        _write_atomic(sf, [])
    return sf


def _load_schedule(schedule_file=None) -> list:
    """Load jobs without discarding corrupt or unsupported schedule data.

    Read-only. To change jobs, use ``_jobs`` so the read and the write happen
    under one lock.
    """
    sf = _ensure_schedule_file(schedule_file)
    return _decode_schedule(sf.read_text(), source=sf)


def _save_schedule(jobs: list, schedule_file=None):
    """Replace the schedule with ``jobs`` atomically (no read-merge)."""
    sf = _ensure_schedule_file(schedule_file)
    _write_atomic(sf, jobs)


def _jobs(schedule_file=None):
    """Locked read-change-write of the schedule (see ``schedule_transaction``)."""
    return schedule_transaction(_resolve_schedule_file(schedule_file))


def parse_schedule_time(time_str: str) -> datetime:
    """
    Parse schedule time string.

    Supports:
        - "10:00" - today at 10:00 (or tomorrow if past)
        - "2026-01-23 10:00" - specific date and time
        - "+1h" - 1 hour from now
        - "+30m" - 30 minutes from now
    """
    now = datetime.now()

    # Relative time (+1h, +30m)
    if time_str.startswith("+"):
        amount = int(time_str[1:-1])
        unit = time_str[-1]
        if unit == "h":
            return datetime.fromtimestamp(now.timestamp() + amount * 3600)
        elif unit == "m":
            return datetime.fromtimestamp(now.timestamp() + amount * 60)
        else:
            raise ValueError(f"Unknown time unit: {unit} (use 'h' or 'm')")

    # Full datetime
    if "-" in time_str and " " in time_str:
        return datetime.strptime(time_str, "%Y-%m-%d %H:%M")

    # Time only (today or tomorrow)
    if ":" in time_str and "-" not in time_str:
        target = datetime.strptime(time_str, "%H:%M")
        target = target.replace(year=now.year, month=now.month, day=now.day)
        if target <= now:
            # Schedule for tomorrow.  `target.replace(day=now.day + 1)` breaks
            # at month-end (e.g. April 30 + 1 → ValueError).  timedelta crosses
            # month / year boundaries cleanly.
            target = target + timedelta(days=1)
        return target

    raise ValueError(f"Cannot parse time: {time_str}")


def schedule_grow(
    platform: str,
    query: str,
    schedule_time: str,
    limit: int = 10,
    min_followers: int = 0,
    fluctuation: int = 0,
    fluctuation_bias: str = "none",
    repeat_interval: str = None,
) -> dict:
    """
    Schedule a grow job for later.

    Args:
        platform: Target platform (twitter only for now)
        query: Search query for discovering users
        schedule_time: When to run (see parse_schedule_time)
        limit: Max users to follow per run
        min_followers: Minimum follower count filter
        fluctuation: Max random fluctuation in minutes
        fluctuation_bias: "early", "late", or "none"
        repeat_interval: Repeat interval (e.g., "+1h", "+30m") or None

    Returns:
        dict with 'success': False and the reason. Nothing is written: scheduled
        and repeating grow jobs are refused (see ``GROW_REFUSED``).
    """
    return {"success": False, "error": GROW_REFUSED}


def schedule_post(
    platform: str,
    text: str,
    schedule_time: str,
    fluctuation: int = 0,
    fluctuation_bias: str = "none",
    *,
    schedule_file=None,
    media: dict = None,
    **kwargs,
) -> dict:
    """
    Schedule a post for later.

    ``media`` maps a role (twitter: ``image``; youtube: ``video_path``,
    ``thumbnail_path``) to a file. Each file's path and SHA-256 are stored; at
    posting time a missing or changed file stops the post.

    Args:
        platform: Target platform (twitter, linkedin, etc.)
        text: Post content
        schedule_time: When to post (see parse_schedule_time)
        fluctuation: Max random fluctuation in minutes (0=disabled, default)
        fluctuation_bias: "early", "late", or "none" (default)
        **kwargs: Additional arguments (subreddit, title, etc.)

    Returns:
        dict with 'success', 'job_id', 'scheduled_for', 'original_time' (if fluctuated)
    """
    try:
        scheduled_dt = parse_schedule_time(schedule_time)
    except ValueError as e:
        return {"success": False, "error": str(e)}

    try:
        media_entries = _record_media(platform, media or {})
    except ValueError as e:
        return {"success": False, "error": str(e)}

    original_dt = scheduled_dt
    if fluctuation > 0:
        scheduled_dt = add_human_fluctuation(
            scheduled_dt, max_minutes=fluctuation, bias=fluctuation_bias
        )

    # Extract metadata from kwargs
    source_file = kwargs.pop("source_file", None)
    headline = kwargs.pop("headline", None)

    job = {
        "id": str(uuid.uuid4())[:8],
        "platform": platform,
        "text": text,
        "scheduled_for": scheduled_dt.isoformat(),
        "created_at": datetime.now().isoformat(),
        "status": "pending",
        "kwargs": kwargs,
    }
    if media_entries:
        job["media"] = media_entries

    # Track source file if provided (e.g., from org mode)
    if source_file:
        job["source_file"] = source_file
    if headline:
        job["headline"] = headline

    # Track original time if fluctuation was applied
    if fluctuation > 0:
        job["original_time"] = original_dt.isoformat()
        job["fluctuation_applied"] = (scheduled_dt - original_dt).total_seconds() / 60

    with _jobs(schedule_file) as jobs:
        jobs.append(job)

    result = {
        "success": True,
        "job_id": job["id"],
        "scheduled_for": scheduled_dt.strftime("%Y-%m-%d %H:%M"),
    }

    if fluctuation > 0:
        result["original_time"] = original_dt.strftime("%Y-%m-%d %H:%M")
        result["fluctuation_minutes"] = job["fluctuation_applied"]

    return result


def _cancel_orphaned_jobs(jobs: list) -> bool:
    """Cancel jobs whose source file no longer exists.

    When source file is renamed/deleted, jobs are cancelled.
    The org file is the source of truth.

    Returns True if any jobs were cancelled.
    """
    cancelled = False
    for job in jobs:
        if job.get("status") != "pending":
            continue
        src = job.get("source_file")
        if src and not Path(src).exists():
            job["status"] = "cancelled"
            job["cancel_reason"] = "source_file_missing"
            cancelled = True
    return cancelled


def list_scheduled(full: bool = False, *, schedule_file=None) -> list:
    """List scheduled jobs.

    Args:
        full: If True, return all jobs including cancelled/completed.
              If False (default), return only pending jobs.
    """
    with _jobs(schedule_file) as jobs:
        # Cancel jobs whose source file is gone
        _cancel_orphaned_jobs(jobs)

    if full:
        # Return all jobs sorted by scheduled time
        return sorted(jobs, key=lambda j: j.get("scheduled_for", ""))

    # Filter to pending only and sort by time
    pending = [j for j in jobs if j.get("status") == "pending"]
    return sorted(pending, key=lambda j: j.get("scheduled_for", ""))


def cancel_scheduled(job_id: str, *, schedule_file=None) -> dict:
    """Cancel a scheduled job. Supports prefix matching like screen -r."""
    with _jobs(schedule_file) as jobs:
        # Find matching jobs (prefix match)
        matches = [
            j
            for j in jobs
            if j["id"].startswith(job_id) and j.get("status") == "pending"
        ]
        if len(matches) == 1:
            matches[0]["status"] = "cancelled"

    if len(matches) == 0:
        return {"success": False, "error": f"Job not found: {job_id}"}
    if len(matches) > 1:
        ids = [m["id"] for m in matches]
        return {
            "success": False,
            "error": f"Ambiguous ID '{job_id}' matches: {', '.join(ids)}",
        }
    return {"success": True, "cancelled": matches[0]["id"]}


def update_source_path(old_path: str, new_path: str) -> dict:
    """Update source_file path for all matching jobs (after file rename)."""
    updated = 0
    with _jobs() as jobs:
        for job in jobs:
            if job.get("source_file") == old_path and job.get("status") == "pending":
                job["source_file"] = new_path
                updated += 1
    return {"success": True, "updated": updated, "new_path": new_path}


def release_job(job_id: str, *, schedule_file=None) -> dict:
    """Let a held (overdue) job run at the next check, after a person decided so."""
    with _jobs(schedule_file) as jobs:
        for job in jobs:
            if job.get("id") == job_id:
                if job.get("status") != "held":
                    return {"success": False, "error": f"Job {job_id} is {job.get('status')}, not held"}
                job["status"] = "pending"
                job["scheduled_for"] = datetime.now().isoformat()
                job["released_at"] = job["scheduled_for"]
                job.pop("held_reason", None)
                return {"success": True, "job_id": job_id}
    return {"success": False, "error": f"No job {job_id}"}


def run_due_jobs(*, schedule_file=None) -> list:
    """Run all jobs that are due. Returns list of results."""
    from .linkedin import LinkedIn
    from .org_files import move_to_posted
    from .reddit import Reddit
    from .twitter import Twitter
    from .youtube import YouTube

    def get_client(platform):
        if platform == "twitter":
            return Twitter()
        elif platform == "linkedin":
            return LinkedIn()
        elif platform == "reddit":
            return Reddit()
        elif platform == "youtube":
            return YouTube()
        raise ValueError(f"Unknown platform: {platform}")

    results = []
    now = datetime.now()
    completed_files = set()

    # 1. Claim the due jobs under the lock, so a second runner skips them and
    #    nobody else's change is lost while the posts run (without the lock).
    #    Grow jobs are refused, and a job overdue by more than OVERDUE_LIMIT is
    #    held for a person instead of being run late with all the others.
    with _jobs(schedule_file) as jobs:
        due = []
        for job in jobs:
            if job.get("status") != "pending":
                continue
            scheduled = datetime.fromisoformat(job["scheduled_for"])
            if scheduled > now:
                continue
            if job.get("type", "post") == "grow":
                job["status"] = "refused"
                job["error"] = GROW_REFUSED
                results.append({"job_id": job["id"], "success": False, "error": GROW_REFUSED})
            elif now - scheduled > OVERDUE_LIMIT:
                hours = int((now - scheduled).total_seconds() // 3600)
                reason = (
                    f"Overdue by {hours} h, so it was not posted. Post it with "
                    f"'socialia schedule release {job['id']}' or cancel it."
                )
                job["status"] = "held"
                job["held_reason"] = reason
                results.append({"job_id": job["id"], "success": False, "held": True, "error": reason})
            else:
                job["status"] = "running"
                job["claimed_at"] = now.isoformat()
                due.append(dict(job))

    for job in due:
        # Job is due
        try:
            job_type = job.get("type", "post")

            if job_type == "grow":  # claimed before this change; never run
                job["status"] = "refused"
                job["error"] = GROW_REFUSED
                results.append({"job_id": job["id"], "success": False, "error": GROW_REFUSED})
            else:
                # Regular post job: planned media must be unchanged
                problem = _media_problem(job)
                if problem:
                    job["status"] = "failed"
                    job["error"] = problem
                    job["executed_at"] = now.isoformat()
                    results.append({"job_id": job["id"], "success": False, "error": problem})
                    continue
                client = get_client(job["platform"])
                kwargs = dict(job.get("kwargs", {}))
                files = {e["role"]: e["path"] for e in job.get("media", [])}
                if "image" in files:
                    upload = client.upload_media(files.pop("image"))
                    if not upload.get("success"):
                        raise RuntimeError(f"Image upload failed: {upload.get('error')}")
                    kwargs["media_ids"] = [upload["media_id"]]
                kwargs.update(files)
                result = client.post(job["text"], **kwargs)
                job["status"] = "completed" if result.get("success") else "failed"
                job["result"] = result
                job["executed_at"] = now.isoformat()
                results.append({"job_id": job["id"], **result})

                # Track completed source files
                if result.get("success") and job.get("source_file"):
                    completed_files.add(job["source_file"])

        except Exception as e:
            job["status"] = "failed"
            job["error"] = str(e)
            results.append({"job_id": job["id"], "success": False, "error": str(e)})

    # 2. Record the outcomes and the repeat jobs under the lock.
    outcome_keys = ("status", "result", "error", "executed_at")
    with _jobs(schedule_file) as jobs:
        by_id = {j["id"]: j for j in jobs}
        for done in due:
            stored = by_id.get(done["id"])
            if stored is not None:
                stored.update({k: done[k] for k in outcome_keys if k in done})
        finished = {
            source_file: [j for j in jobs if j.get("source_file") == source_file]
            for source_file in completed_files
        }

    # 3. Move fully posted source files to posted/, then record the new paths.
    moved = {}
    for source_file, file_jobs in finished.items():
        if all(j.get("status") in ("completed", "cancelled") for j in file_jobs):
            src_path = Path(source_file)
            if src_path.exists():
                new_path = move_to_posted(src_path)
                if new_path and new_path != src_path:
                    moved[source_file] = str(new_path)
    if moved:
        with _jobs(schedule_file) as jobs:
            for j in jobs:
                if j.get("source_file") in moved:
                    j["source_file"] = moved[j["source_file"]]

    return results


def run_daemon(interval: int = 60):
    """Run scheduler daemon that checks for due jobs."""
    click.echo(f"Scheduler daemon started (checking every {interval}s)")
    click.echo(f"Schedule file: {SCHEDULE_FILE}")
    click.echo("Press Ctrl+C to stop")

    try:
        while True:
            results = run_due_jobs()
            for r in results:
                status = "✅" if r.get("success") else "❌"
                click.echo(f"{status} Job {r['job_id']}: {r}")
            time.sleep(interval)
    except KeyboardInterrupt:
        click.echo("\nDaemon stopped")
