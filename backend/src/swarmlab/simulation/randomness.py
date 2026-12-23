"""Versioned random streams for reproducible simulation runs."""

from hashlib import sha256
from random import Random

MAX_ROOT_SEED = (1 << 64) - 1
RNG_VERSION = 1


def make_rng(root_seed: int, namespace: str) -> Random:
    """Create a stream independently of draws from other namespaces."""
    prefix = f"swarmlab/rng/v{RNG_VERSION}\0".encode("ascii")
    payload = prefix + root_seed.to_bytes(8, "big") + namespace.encode("utf-8")
    stream_seed = int.from_bytes(sha256(payload).digest(), "big")
    return Random(stream_seed)
