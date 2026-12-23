"""Local operator commands for the checkpoint catalog and artifact audit."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from .artifacts import ArtifactUnavailable
from .paths import default_data_dir
from .repository import Repository


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m swarmlab.storage")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("import-checkpoint")
    register.add_argument("source", type=Path)
    commands.add_parser("reconcile")
    args = parser.parse_args(argv)
    try:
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
    except (OSError, ValueError, ArtifactUnavailable) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
