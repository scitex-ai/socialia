"""Exercise the tag guard used by the GitHub release workflow."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[2]
    / ".github/workflows/pypi-publish-and-github-release-on-tag.yml"
)


def _jobs():
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]


@pytest.mark.parametrize(
    "tag,exit_code",
    [
        ("v0.6.0", 0),
        ("v0.6.0rc1", 0),
        ("main", 1),
        ("0.6.0", 1),
        ("refs/tags/v0.6.0", 1),
        ("v0.6.0\nextra=value", 1),
        ("", 1),
    ],
)
def test_release_tag_guard(tag, exit_code):
    # Arrange
    guard = _jobs()["prove"]["steps"][0]["run"]
    # Act
    result = subprocess.run(
        ["bash", "-c", guard],
        env={"PATH": os.defpath, "TAG": tag},
        check=False,
        timeout=5,
    )
    # Assert
    assert result.returncode == exit_code


def test_publish_waits_for_verified_package():
    # Arrange
    publish = _jobs()["publish"]
    # Act
    prerequisites = set(publish["needs"])
    # Assert
    assert prerequisites == {"prove", "build", "inspect", "install"}
