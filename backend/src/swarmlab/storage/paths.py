"""Shared default data directory for local storage entry points."""

import os
from pathlib import Path


def default_data_dir() -> Path:
    if configured := os.environ.get("SWARMLAB_DATA_DIR"):
        return Path(configured)
    if local_app_data := os.environ.get("LOCALAPPDATA"):
        return Path(local_app_data) / "SwarmLab"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "swarmlab"
