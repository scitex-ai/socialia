"""Check demo configuration from a portable working directory."""

import subprocess
import sys
from pathlib import Path


def test_demo_config_finds_videos_in_the_working_directory(tmp_path):
    # Arrange
    video = Path("media/videos/scitex-automated-research-demo.mp4")
    (tmp_path / video).parent.mkdir(parents=True)
    (tmp_path / video).touch()
    script = (
        "from socialia.youtube_batch import create_scitex_config\n"
        "for entry in create_scitex_config()['videos']:\n"
        "    print(entry['path'])"
    )
    # Act
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    # Assert
    assert result.stdout.splitlines() == [str(video)]
