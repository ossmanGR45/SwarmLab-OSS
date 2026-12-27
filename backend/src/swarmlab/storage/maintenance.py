"""Copy a stopped local store and verify the new copy."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .artifacts import ArtifactKind, ArtifactStore
from .locking import own_data_directory
from .repository import INCOMPLETE_COPY_MARKER, ReconciliationIssue, reconcile_artifacts
from .schema import SCHEMA_VERSION


def copy_store(source: Path, destination: Path) -> list[ReconciliationIssue]:
    source = source.resolve(strict=True)
    if destination.exists() or destination.is_symlink() or destination.is_junction():
        raise ValueError("copy destination must be a new directory")
    destination = destination.resolve()
    if destination.is_relative_to(source):
        raise ValueError("copy destination must be outside the source store")

    database = source / "swarmlab.sqlite3"
    files = source / "files"
    directories = [files, *(files / kind.value for kind in ArtifactKind)]
    if not database.is_file() or database.is_symlink():
        raise ValueError("source must contain a regular swarmlab.sqlite3 file")
    if any(
        not path.is_dir() or path.is_symlink() or path.is_junction()
        for path in directories
    ):
        raise ValueError("source must contain real managed artifact directories")

    with TemporaryDirectory(
        dir=destination.parent, prefix=".swarmlab-copy-"
    ) as temporary:
        staged = Path(temporary)
        with own_data_directory(source):
            if (source / INCOMPLETE_COPY_MARKER).exists():
                raise ValueError("source store copy was interrupted")
            with closing(
                sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
            ) as db:
                if db.execute("PRAGMA user_version").fetchone()[0] not in (
                    1,
                    2,
                    SCHEMA_VERSION,
                ):
                    raise ValueError(
                        "source has an unsupported repository schema version"
                    )
                with closing(sqlite3.connect(staged / database.name)) as copy:
                    db.backup(copy)
                    if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise ValueError("copied database failed its integrity check")

            for directory in directories[1:]:
                target = staged / files.name / directory.name
                target.mkdir(parents=True)
                for item in directory.iterdir():
                    if item.is_symlink() or item.is_junction() or not item.is_file():
                        raise ValueError(
                            "managed artifact entries must be regular files"
                        )
                    shutil.copy2(item, target / item.name)

        with closing(sqlite3.connect(staged / database.name)) as audit:
            audit.row_factory = sqlite3.Row
            issues = reconcile_artifacts(audit, ArtifactStore(staged / files.name))
        if any(issue.reason != "orphan" for issue in issues):
            return issues
        destination.mkdir()
        with own_data_directory(destination):
            if any(path.name != "runner.lock" for path in destination.iterdir()):
                raise ValueError("copy destination was initialized concurrently")
            marker = destination / INCOMPLETE_COPY_MARKER
            marker.touch(exist_ok=False)
            (staged / files.name).rename(destination / files.name)
            (staged / database.name).rename(destination / database.name)
            marker.unlink()
        return issues
