import json
from importlib.metadata import version
from pathlib import Path

from swarmlab.api.app import app


def test_installed_app_exposes_openapi_metadata() -> None:
    info = app.openapi()["info"]

    assert info["title"] == "SwarmLab"
    assert info["version"] == version("swarmlab")


def test_checked_openapi_matches_the_application() -> None:
    path = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
    assert json.loads(path.read_bytes()) == app.openapi()
