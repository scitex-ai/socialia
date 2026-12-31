"""Read and write the schedule file safely.

Decoding rejects malformed or ambiguous JSON. Every change goes through
``schedule_transaction``: an exclusive lock on a sidecar ``<file>.lock`` covers
read, change and write, and the write replaces the file atomically. Two
processes (the daemon and a CLI call, or two agents) therefore cannot lose each
other's jobs, and a crash never leaves a half-written file.

The lock uses ``fcntl`` (Linux, macOS, WSL).
"""

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def _decode_schedule(text: str, *, source: Path) -> list:
    """Return job objects, rejecting malformed or ambiguous JSON storage."""

    def reject_duplicate_keys(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ValueError(
                    f"Schedule file {source} contains duplicate object key {key!r}"
                )
            record[key] = value
        return record

    try:
        jobs = json.loads(text, object_pairs_hook=reject_duplicate_keys)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Schedule file {source} is not valid JSON: {error}"
        ) from error
    if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
        raise ValueError(f"Schedule file {source} must contain a list of job objects")
    return jobs


def _write_atomic(path: Path, jobs: list) -> None:
    """Replace ``path`` with the encoded jobs in one rename."""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(jobs, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def schedule_transaction(path: Path):
    """Yield the job list under an exclusive lock; save it when the block ends.

    An exception inside the block leaves the file untouched. A schedule file
    that does not decode raises ``ValueError`` before anything is written.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with open(lock_path, "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if not path.exists():
                _write_atomic(path, [])
            jobs = _decode_schedule(path.read_text(), source=path)
            yield jobs
            _write_atomic(path, jobs)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
