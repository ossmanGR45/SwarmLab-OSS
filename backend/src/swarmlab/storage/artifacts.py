"""Publish and verify bounded immutable local artifacts."""

import os
import re
import stat
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from swarmlab.simulation.checkpoints import MAX_CHECKPOINT_BYTES

MAX_SNAPSHOT_BYTES = 512 * 1024


class ArtifactKind(StrEnum):
    SNAPSHOT = "snapshot"
    CHECKPOINT = "checkpoint"


class ArtifactUnavailable(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__("managed artifact is unavailable")
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Artifact:
    id: str
    kind: ArtifactKind
    key: str
    size: int
    sha256: str
    version: int = 1


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        if _is_link(root):
            raise ValueError("artifact root must be a real directory")
        root.mkdir(parents=True, exist_ok=True)
        self.root = root.resolve(strict=True)
        for kind in ArtifactKind:
            directory = self.root / kind.value
            if _is_link(directory):
                raise ValueError("managed artifact directory must be a real directory")
            directory.mkdir(exist_ok=True)

    def publish(self, kind: ArtifactKind, raw: bytes) -> Artifact:
        if len(raw) > _limit(kind):
            raise ValueError("artifact exceeds its byte limit")
        artifact_id = uuid4().hex
        key = f"{kind.value}/{artifact_id}.json"
        destination = self._path(kind, key)
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(
                dir=destination.parent, prefix=".writing-", delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return Artifact(artifact_id, kind, key, len(raw), sha256(raw).hexdigest())

    def read(self, ref: Artifact) -> bytes:
        if ref.version != 1:
            raise ArtifactUnavailable("unsupported_version")
        path = self._path(ref.kind, ref.key)
        try:
            info = path.stat(follow_symlinks=False)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_size != ref.size
                or ref.size > _limit(ref.kind)
            ):
                raise ArtifactUnavailable("corrupt")
            with path.open("rb") as stream:
                raw = stream.read(ref.size + 1)
        except FileNotFoundError as exc:
            raise ArtifactUnavailable("missing") from exc
        except OSError as exc:
            raise ArtifactUnavailable("unreadable") from exc
        if len(raw) != ref.size or sha256(raw).hexdigest() != ref.sha256:
            raise ArtifactUnavailable("corrupt")
        return raw

    def keys(self) -> set[str]:
        keys = set()
        for kind in ArtifactKind:
            directory = self.root / kind.value
            if _is_link(directory) or not directory.is_dir():
                continue
            for path in directory.iterdir():
                if path.name.startswith(".writing-") or re.fullmatch(
                    r"[0-9a-f]{32}\.json", path.name
                ):
                    keys.add(f"{kind.value}/{path.name}")
        return keys

    def _path(self, kind: ArtifactKind, key: str) -> Path:
        directory = self.root / kind.value
        if re.fullmatch(rf"{kind.value}/[0-9a-f]{{32}}\.json", key) is None:
            raise ArtifactUnavailable("unsafe_path")
        path = self.root / key
        if (
            _is_link(self.root)
            or _is_link(directory)
            or _is_link(path)
            or not path.resolve().is_relative_to(self.root)
        ):
            raise ArtifactUnavailable("unsafe_path")
        return path


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _limit(kind: ArtifactKind) -> int:
    return MAX_SNAPSHOT_BYTES if kind is ArtifactKind.SNAPSHOT else MAX_CHECKPOINT_BYTES
