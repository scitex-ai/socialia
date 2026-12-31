---
description: |
  [TOPIC] Python Api
  [DETAILS] Python API reference — platform client classes, methods, and utility functions.
tags: [socialia-python-api]
---

# Python API

Public clients and helpers load on first attribute
access. Plain imports and CLI setup metadata do not construct the MCP registry.
`dir(socialia)` still exposes the public names.

## Platform Clients

| Class | Methods | Notes |
|-------|---------|-------|
| `Twitter()` | `post()`, `delete()`, `post_thread()` | Twitter/X API v2 |
| `LinkedIn()` | `post()`, `delete()` | LinkedIn API |
| `Reddit()` | `post()`, `delete()` | Reddit API |
| `Slack()` | `post()`, `delete()` | Slack webhooks |
| `YouTube()` | `post()`, `delete()` | YouTube Data API |
| `GoogleAnalytics()` | `track_event()`, `get_page_views()`, `get_traffic_sources()`, `get_realtime_users()` | GA4; Measurement Protocol for events, Data API for reports |

## Analytics setup and results

`GoogleAnalytics.track_event()` sends events using the measurement ID and API
secret. The three `get_*` methods query the Data API and require the
`socialia[analytics]` extra, a property ID and Google application credentials.
Methods return dictionaries: check `result["success"]` before reading metrics;
failed requests include `result["error"]`.

The implementation is `src/socialia/analytics.py`; the public CLI adapter is
`src/socialia/cli/_commands.py::cmd_analytics`. Existing controls in
`tests/test_analytics.py` cover event success/failure with an injected HTTP
client, credential lookup and analytics CLI help. They do not establish live
Google ingestion or successful credentialed Data API reports.

## Utility Functions

| Function | Purpose |
|----------|---------|
| `move_to_scheduled(path)` | Move draft to scheduled directory |
| `move_to_posted(path)` | Move to posted directory after publishing |
| `ensure_project_dirs()` | Create project directory structure |
| `PLATFORM_STRATEGIES` | Platform content-strategy guidance text; `{}` if optional MCP support cannot import |

## Schedule files

Scheduler functions in `socialia.scheduler` initialize a missing schedule file
with an empty list. An existing file must contain a JSON list of dictionaries.
Malformed JSON, duplicate object fields (including escaped names or nested
objects), or another container shape raises `ValueError` without replacing
the file; filesystem read errors also propagate. Inspect and repair a damaged
queue before retrying. Existing job fields and extension metadata are retained.

Queue changes take an exclusive file lock and replace the JSON file atomically.
A post more than 24 hours overdue is held until released or cancelled. After
an interruption, check the platform before retrying a job marked as running.
