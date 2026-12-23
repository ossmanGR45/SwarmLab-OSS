"""Local operator commands for checkpoint, audit, and offline store operations."""

import argparse
import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from .artifacts import ArtifactUnavailable
from .maintenance import copy_store
from .paths import default_data_dir
from .repository import Repository


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m swarmlab.storage")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("import-checkpoint")
    register.add_argument("source", type=Path)
    commands.add_parser("reconcile")
    backup = commands.add_parser(
        "backup", help="copy a stopped store to a new directory"
    )
    backup.add_argument("destination", type=Path)
    restore = commands.add_parser(
        "restore", help="copy a backup to a new data directory"
    )
    restore.add_argument("source", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in {"backup", "restore"}:
            source, destination = (
                (args.data_dir, args.destination)
                if args.command == "backup"
                else (args.source, args.data_dir)
            )
            issues = copy_store(source, destination)
            print(json.dumps([asdict(issue) for issue in issues]))
            return int(bool(issues))

        repository = Repository(args.data_dir)
        if args.command == "import-checkpoint":
            checkpoint = repository.import_checkpoint(args.source)
            print(
                json.dumps({"id": checkpoint.id, "population": checkpoint.population})
            )
            return 0
        issues = repository.reconcile()
        print(json.dumps([asdict(issue) for issue in issues]))
        return int(bool(issues))
    except (
        OSError,
        ValueError,
        RuntimeError,
        sqlite3.Error,
        ArtifactUnavailable,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
