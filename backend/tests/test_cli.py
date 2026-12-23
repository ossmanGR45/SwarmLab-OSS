import json
import subprocess
import sys

import pytest


def run_cli(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "swarmlab.cli", *args],
        capture_output=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("policy", "ticks", "survivors", "entries", "digest"),
    [
        (
            "random",
            56,
            0,
            186,
            "5019a457aebb723e6f5ec46e5297e33567efeb30882082733b6527ff4ece2ddb",
        ),
        (
            "heuristic",
            100,
            10,
            414,
            "a0b8724265cca9816e881493c19ef2225665d264607aa68b9f1be388a33b4bed",
        ),
    ],
)
def test_reproducible_cli_reports_and_known_ledger_results(
    policy: str, ticks: int, survivors: int, entries: int, digest: str
) -> None:
    args = (
        "--policy",
        policy,
        "--seed",
        "42",
        "--width",
        "10",
        "--height",
        "11",
        "--population",
        "10",
        "--ticks",
        "100",
    )
    first = run_cli(*args)
    repeat = run_cli(*args)
    assert first.returncode == repeat.returncode == 0
    assert first.stderr == repeat.stderr == b""
    assert first.stdout == repeat.stdout
    report = json.loads(first.stdout)
    assert report["config"]["policy"] == policy
    assert report["config"]["world"] == {"root_seed": "42", "width": 10, "height": 11}
    assert (
        report["initial_state_sha256"]
        == "1a29022c385a6ac72cf315952b49f95ef78bc1015361d143f7699d4bd8b359d6"
    )
    assert report["ledger"] == {"entry_count": entries, "sha256": digest}
    assert report["measurements"]["ticks_executed"] == ticks
    assert report["measurements"]["surviving_agents"] == survivors
    assert report["stop_reason"] == ("time_limit" if survivors else "extinction")
    final = report["final_state"]
    assert (
        final["market"]["treasury"] + sum(agent["money"] for agent in final["agents"])
        == 1500
    )
    assert sum(report["measurements"]["executed_actions"].values()) == sum(
        agent["action_count"] for agent in final["agents"]
    )


def test_cli_preserves_unsigned_64_bit_seed_as_decimal_text() -> None:
    result = run_cli(
        "--seed",
        "00018446744073709551615",
        "--population",
        "10",
        "--initial-energy",
        "1",
    )
    assert result.returncode == 0
    assert (
        json.loads(result.stdout)["config"]["world"]["root_seed"]
        == "18446744073709551615"
    )


@pytest.mark.parametrize(
    ("flag", "value", "message"),
    [
        ("--seed", "18446744073709551616", b"seed must be a decimal integer"),
        ("--seed", "-1", b"seed must be a decimal integer"),
        ("--width", "9", b"width must be an integer between 10 and 100"),
        ("--ticks", "99", b"duration must be an integer between 100 and 10000"),
        ("--policy", "unknown", b"invalid choice"),
    ],
)
def test_cli_rejects_invalid_configuration(
    flag: str, value: str, message: bytes
) -> None:
    result = run_cli(flag, value)
    assert result.returncode == 2
    assert result.stdout == b""
    assert message in result.stderr
