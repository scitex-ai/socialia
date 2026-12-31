# Changelog

All notable changes to `socialia` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.6.0] - 2026-12-31

- Scheduled posts retain X images and YouTube videos and thumbnails. A missing
  or changed attachment stops the post. X uploads use v2 media endpoints with
  OAuth 1.0a for existing apps.
- The scheduler preserves concurrent updates and rejects malformed queues.
  Posts overdue by more than 24 hours can be released or cancelled. Scheduled
  follow jobs are refused. After an interruption, check the platform before
  retrying posts still marked as running.
- Shell completion installs a drop-in file for Bash or Zsh.
- MCP starts over stdio, exposes the analytics catalog and per-platform status,
  and emits client setup JSON with placeholder credentials. Clients load on
  first use.

## [0.5.11]

### Changed

- **No-mocks + test-quality migration** (PR #33). The entire `tests/` tree
  is rewritten to exercise real collaborators — `unittest.mock`,
  `pytest-mock`, and `monkeypatch` are gone (PA-306 audit: 0). Every test
  now satisfies the SciTeX test-quality contract (PA-307 audit: 0):
  AAA marker comments, descriptive `>= 3`-word name, and exactly one
  assertion. Net suite: 252 passed / 3 skipped under both deterministic
  and `pytest-randomly` random orderings.
- `Twitter`, `LinkedIn`, and `GoogleAnalytics` accept new keyword-only
  collaborator hooks (`session_factory=`, `http=`) so consumers can
  inject a fake or alternative HTTP client without monkey-patching.
  Defaults preserve the previous module-level behaviour.
- `scheduler.schedule_post` / `list_scheduled` / `cancel_scheduled` /
  `run_due_jobs` accept `schedule_file=` so callers can point the
  job store at a `tmp_path` (or any other location) without mutating
  module globals.

### Fixed

- CI: `[dev]` extras now include `pytest-cov` and `pytest-randomly`, so
  the `pytest --cov=src/socialia --cov-report=xml` invocation in
  `pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml` resolves cleanly.
- Docs: `sphinx-build -W` is now warning-clean (was: 109 warnings →
  errors on every PR build). Three root causes addressed —
  `GoogleAnalytics` docstring `SOCIALIA_:` token (parsed as RST
  hyperlink), `track_event` example block (Napoleon definition-list
  parsing), and `automodule::` + per-class `autoclass::` collision in
  `docs/sphinx/api/socialia.rst`.

## [0.5.9]

- Initial CHANGELOG entry — see git log for prior history.
