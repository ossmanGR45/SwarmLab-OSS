"""Verify the SwarmLab local distribution in an isolated runtime environment."""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tomllib
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZIP_DEFLATED, ZipFile

import swarmlab
from swarmlab.local_lab import local_server

DIRECT_HTTP = build_opener(ProxyHandler({}))
SAMPLE = {
    "name": "Village example",
    "config": {
        "seed": "42",
        "width": 12,
        "height": 12,
        "population": 10,
        "duration": 100,
        "snapshotEvery": 1,
        "policy": "heuristic",
        "energyCap": 100,
        "initialEnergy": 100,
        "initialMoney": 50,
    },
}


@contextmanager
def serve(frontend, data_dir):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = local_server(frontend, data_dir, port, log_level="warning")
        server_thread = Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        server_thread.start()
        try:
            deadline = monotonic() + 15
            while not server.started:
                assert server_thread.is_alive() and monotonic() < deadline
                sleep(0.02)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            server_thread.join(10)
            assert not server_thread.is_alive(), "server did not finish shutdown"


def get(base, path, body=None):
    req = Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with DIRECT_HTTP.open(req, timeout=10) as response:
        return response.read()


def document(base, path, body=None):
    return json.loads(get(base, path, body))


def run_sample(base, experiment_id):
    receipt = document(base, f"/api/experiments/{experiment_id}/runs", {})
    path = f"/api/runs/{receipt['id']}"
    deadline = monotonic() + 45
    while monotonic() < deadline:
        run = document(base, path)
        if run["status"] not in {"queued", "running"}:
            assert run["status"] == "completed" and run["lastCommittedTick"] == 99
            return path
        sleep(0.1)
    raise TimeoutError("Village sample did not reach its terminal state")


def results(base, run_path):
    metrics = document(base, run_path + "/metrics?limit=200")
    snapshots = document(base, run_path + "/snapshots?limit=200")
    assert len(metrics["items"]) == 100 and metrics["nextCursor"] is None
    assert len(snapshots["items"]) == 101 and snapshots["nextCursor"] is None
    return metrics, snapshots


def storage(work, data_dir, *command, success=True):
    process = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "swarmlab.storage",
            "--data-dir",
            data_dir,
            *command,
        ],
        cwd=work,
        text=True,
        capture_output=True,
        timeout=25,
    )
    if success:
        assert process.returncode == 0, process.stderr or process.stdout
        return json.loads(process.stdout)
    assert process.returncode != 0, "maintenance unexpectedly succeeded"
    return process.stderr


def check_installed(root):
    assert Path(swarmlab.__file__).is_relative_to(Path(sys.prefix)), swarmlab.__file__
    frontend = root / "frontend"
    source = root / "primary"
    backup = root / "backup"
    restored = root / "restored"
    try:
        local_server(frontend, frontend / "data", 8000)
    except ValueError as exc:
        assert "must be separate" in str(exc)
    else:
        raise AssertionError("the launcher accepted data under the frontend directory")

    checkpoint = storage(root, source, "import-checkpoint", root / "checkpoint.json")
    with serve(frontend, source) as base:
        html = get(base, "/").decode()
        match = re.search(r'src="(/assets/[^"]+\.js)"', html)
        assert match and get(base, match[1]), "built browser entry point is missing"
        info = document(base, "/openapi.json")["info"]
        assert info["title"] == "SwarmLab" and info["version"] == version("swarmlab")
        assert get(base, "/THIRD_PARTY_NOTICES.txt")
        assert document(base, "/api/settings/limits")["snapshotsPerRun"] == 256
        experiment_id = document(base, "/api/experiments", SAMPLE)["id"]
        first = run_sample(base, experiment_id)
        second = run_sample(base, experiment_id)
        expected = results(base, first)
        assert expected == results(base, second), (
            "seeded rerun changed committed output"
        )
        source_run = document(base, first)
        catalog = document(base, "/api/checkpoints")
        assert [item["id"] for item in catalog["items"]] == [checkpoint["id"]]
        assert "already has a supervisor" in storage(
            root, source, "backup", backup, success=False
        )
        assert not backup.exists()

    assert storage(root, source, "backup", backup) == []
    assert storage(root, restored, "restore", backup) == []
    assert storage(root, restored, "reconcile") == []
    assert "new directory" in storage(root, restored, "restore", backup, success=False)
    with serve(frontend, restored) as base:
        assert document(base, first) == source_run
        assert results(base, first) == expected
        assert results(base, second) == expected
        assert document(base, "/api/checkpoints") == catalog
        exported = document(base, first + "/export?format=json")
        assert exported["metrics"] == expected[0]["items"]
        assert exported["coverage"]["observedTicks"] == 100

    corrupt_backup = root / "corrupt-backup"
    shutil.copytree(backup, corrupt_backup)
    snapshot = next((corrupt_backup / "files" / "snapshot").glob("*.json"))
    snapshot.write_bytes(b"broken fixture")
    rejected = root / "rejected"
    storage(root, rejected, "restore", corrupt_backup, success=False)
    assert not rejected.exists(), "a corrupt backup was published"

    print("Verified installed lab, two matching 100-tick runs and 101 snapshots each.")
    print("Backup and restore preserved both runs, exports and the audited checkpoint.")


def check_versions(repository):
    backend = repository / "backend"
    frontend = repository / "frontend"
    manifest = tomllib.loads((backend / "pyproject.toml").read_text("utf-8"))
    target = manifest["project"]["version"]
    package = json.loads((frontend / "package.json").read_bytes())
    lock = json.loads((frontend / "package-lock.json").read_bytes())
    schema = json.loads((repository / "docs/openapi.json").read_bytes())
    assert target == version("swarmlab") == schema["info"]["version"]
    assert manifest["project"]["license"] == package["license"] == "Apache-2.0"
    assert lock["packages"][""]["license"] == package["license"]
    assert (
        target
        == package["version"]
        == lock["version"]
        == lock["packages"][""]["version"]
    )
    return target


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_bundle(repository, wheel, target):
    dist = repository / "frontend/dist"
    notices = (dist / "THIRD_PARTY_NOTICES.txt").read_text("utf-8")
    modules = repository / "frontend/node_modules"
    for name in ("react", "react-dom", "scheduler"):
        assert (modules / name / "LICENSE").read_text("utf-8").strip() in notices
    requirements = subprocess.check_output(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--no-header",
            "--no-annotate",
        ],
        cwd=repository / "backend",
        timeout=45,
    )
    bundle = wheel.parent / f"SwarmLab-{target}-local.zip"
    with ZipFile(bundle, "x", compression=ZIP_DEFLATED) as archive:
        archive.write(wheel, wheel.name)
        archive.writestr(
            "requirements.txt",
            requirements + f"\n./{wheel.name} --hash=sha256:{digest(wheel)}\n".encode(),
        )
        for file in sorted(dist.rglob("*")):
            if file.is_file():
                archive.write(file, Path("frontend") / file.relative_to(dist))
        for name in ("LICENSE", "NOTICE", "SECURITY.md"):
            archive.write(repository / name, name)
        archive.writestr(
            "START.txt",
            f"""SwarmLab {target} | Local lab

Extract the ZIP to a new directory. Open a terminal there.
Use uv 0.13.12 and Python 3.14. First install needs network or a populated cache.

uv venv --python 3.14
uv pip install --python .venv --require-hashes -r requirements.txt

Windows PowerShell
  .\\.venv\\Scripts\\swarmlab-lab.exe --frontend frontend --data-dir data
Ubuntu
  ./.venv/bin/swarmlab-lab --frontend frontend --data-dir data

Open http://127.0.0.1:8000/ and choose Save Village example, then Queue run.
Expect 100 ticks and 101 snapshots. Stop with Ctrl+C. Keep the data directory
when upgrading. Back it up with the server stopped before replacing anything.
Browser notices are in frontend/THIRD_PARTY_NOTICES.txt.
""",
        )
    return bundle


def install_and_check(repository, work, output):
    target = check_versions(repository)
    backend = repository / "backend"
    distribution = work / "dist"
    subprocess.run(
        [
            "uv",
            "build",
            "--python",
            sys.executable,
            "--no-build-isolation",
            "--out-dir",
            distribution,
        ],
        cwd=backend,
        check=True,
        timeout=60,
    )
    (wheel,) = distribution.glob("*.whl")
    (sdist,) = distribution.glob("*.tar.gz")
    assert wheel.name.startswith(f"swarmlab-{target}-")
    assert sdist.name == f"swarmlab-{target}.tar.gz"
    with tarfile.open(sdist, "r:gz") as archive, ZipFile(wheel) as built:
        for name in ("LICENSE", "NOTICE"):
            expected = (repository / name).read_text("utf-8")
            packaged = built.read(f"swarmlab-{target}.dist-info/licenses/{name}")
            assert packaged.decode().replace("\r\n", "\n") == expected
            assert f"swarmlab-{target}/{name}" in archive.getnames()
        assert any(
            name.endswith("/src/swarmlab/local_lab.py") for name in archive.getnames()
        )

    bundle = build_bundle(repository, wheel, target)
    with ZipFile(bundle) as archive:
        archive.extractall(work)
    environment = work / ".venv"
    subprocess.run(
        ["uv", "venv", "--python", "3.14"],
        cwd=work,
        check=True,
        timeout=90,
    )
    bin_path = environment / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = bin_path / ("python" + suffix)
    for command in [
        [
            "uv",
            "pip",
            "install",
            "--python",
            ".venv",
            "--require-hashes",
            "-r",
            "requirements.txt",
        ],
        ["uv", "pip", "check", "--python", python],
        [bin_path / ("swarmlab-lab" + suffix), "--help"],
    ]:
        subprocess.run(command, check=True, cwd=work, timeout=45)

    shutil.copy2(
        repository / "research" / "evaluation-v1" / "checkpoint.json",
        work / "checkpoint.json",
    )
    script = shutil.copy2(__file__, work / "package_smoke.py")
    subprocess.run(
        [python, "-I", script, "--installed", work], cwd=work, check=True, timeout=150
    )
    if output:
        output.mkdir(parents=True)
        files = (bundle, wheel, sdist)
        for file in files:
            shutil.copy2(file, output)
        (output / "SHA256SUMS").write_text(
            "".join(f"{digest(file)}  {file.name}\n" for file in files),
            encoding="ascii",
            newline="\n",
        )
        print(f"Saved verified {target} packages to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Keep packages in a new directory")
    parser.add_argument("--installed", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.installed:
        check_installed(args.installed)
    else:
        repository = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix="swarmlab-package-") as directory:
            install_and_check(repository, Path(directory), args.out)


if __name__ == "__main__":
    main()
