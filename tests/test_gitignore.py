"""The ignore rules that keep voice recordings out of the public repository."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

GITIGNORE = Path(__file__).resolve().parents[1] / ".gitignore"
RECORDINGS = [
    "voice-reference/reference.wav", "voice-reference/reference.txt", "voice-reference/recording.m4a",
    "voice-reference/recording.ogg", "voice-reference/previous/20261223T000000/reference.wav",
    "trials/reference.flac", "workers/voice/trials/reference.flac", "workers/voice/trials/reference.txt",
]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_no_voice_recording_can_be_added(tmp_path):
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}           # only the rules of this repository count
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, env=env)
    shutil.copy(GITIGNORE, tmp_path / ".gitignore")
    out = subprocess.run(["git", "check-ignore", "--no-index", *RECORDINGS, "voice-reference/README.md"], cwd=tmp_path, env=env,
                         capture_output=True, text=True).stdout
    assert out.splitlines() == RECORDINGS                                          # the README stays in the repository
