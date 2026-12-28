# Local installation and packaging

SwarmLab runs on one CPU workstation. The built frontend, REST API, and live stream share a loopback server. A writable data directory stores the SQLite database, snapshots and checkpoints.

## Verified platforms and tools

| Platform | Verification |
| --- | --- |
| Windows x64 | Clean install and production launcher on Windows 11. Wheel, browser and backup checks in Windows CI. |
| Ubuntu x64 | Clean install, wheel, browser and backup checks in Ubuntu CI. |

Use CPython 3.14, uv 0.13.12, Node.js 24.22.3, and npm 11.19.1. The backend runtime and frontend build use the checked-in locks. The browser check uses Chromium. See the [developer toolchain](DEVELOPMENT.md#toolchain) for installation links and the [CI workflow](../.github/workflows/ci.yml) for the platform matrix.

## Install the local ZIP

Download the local ZIP and checksum file from the [v1.2.0 release](https://github.com/ossmanGR45/SwarmLab-OSS/releases/tag/v1.2.0). Compare the ZIP’s SHA-256 against the matching `SHA256SUMS` using `Get-FileHash` in PowerShell or `sha256sum` on Ubuntu. Extract into a fresh directory and open a terminal there. You need uv and Python 3.14. The browser app is prebuilt. The first install downloads pinned Python dependencies unless cached.

```sh
uv venv --python 3.14
uv pip install --python .venv --require-hashes -r requirements.txt
```

On Windows PowerShell run `.\.venv\Scripts\swarmlab-lab.exe --frontend frontend --data-dir data`. On Ubuntu run `./.venv/bin/swarmlab-lab --frontend frontend --data-dir data`. Open [the lab](http://127.0.0.1:8000/) and [run the sample](#reproduce-a-sample). The `data` directory holds your work. Keep it when replacing the application. For the storage commands below, replace `uv run --project backend --no-sync python` with `.\.venv\Scripts\python.exe` or `./.venv/bin/python` and use `data` as the source path.

## Install and start

From a clean checkout at the revision you want to run, execute these commands in its root directory. They work in PowerShell and Bash.

```text
uv sync --project backend --locked --no-dev
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend --no-sync swarmlab-lab
```

Open **http://127.0.0.1:8000/**. The experiment builder confirms that the browser assets loaded. The API schema is available at **http://127.0.0.1:8000/openapi.json**. Stop the launcher with Ctrl+C and wait for application shutdown before copying or upgrading the store.

The launcher accepts `--frontend` for the built frontend directory, `--port` for a different local port, and `--data-dir` for a writable store. The frontend and data directories must be separate. `SWARMLAB_DATA_DIR` sets the default data directory when the flag is omitted. Otherwise the data directory is `%LOCALAPPDATA%\SwarmLab` on Windows and `$XDG_DATA_HOME/swarmlab` on Linux, with `~/.local/share/swarmlab` as the Linux fallback. Use one server per data directory. [Data model](DATA_MODEL.md#sqlite-repository-v1)

For a disposable store, pass an explicit directory:

```text
uv run --project backend --no-sync swarmlab-lab --port 8000 --data-dir artifacts/local
```

## Reproduce a sample

Choose **Save Village example**, **Queue run**, then **Open laboratory**. The preset uses seed 42 with 10 rule-based agents on a 12 × 12 grid and records every tick. On **Results**, expect **100 / 100 observed ticks** and **101 committed snapshots**, including the starting state. Open the experiment again and queue a second run. Its JSON metrics match the first run's measurements. Run IDs, timestamps and export revision tokens identify individual runs or captures. [Village controls](DEVELOPMENT.md#watch-the-village-example)

## Back up, restore and upgrade

Stop the server and all storage writers, including checkpoint imports. Backups include the SQLite database and the managed snapshot and checkpoint files. Run these commands from the repository root for the disposable example above. For another store, substitute its data path. Each copy needs a fresh destination outside the source folder. Create the destination's parent first. The source directory must allow creation of the supervisor lock file. To restore from read-only media, first copy the backup to a writable local directory.

```text
uv run --project backend --no-sync python -m swarmlab.storage --data-dir artifacts/local backup artifacts/backup-v1
uv run --project backend --no-sync python -m swarmlab.storage --data-dir artifacts/restored restore artifacts/backup-v1
uv run --project backend --no-sync python -m swarmlab.storage --data-dir artifacts/restored reconcile
uv run --project backend --no-sync swarmlab-lab --data-dir artifacts/restored
```

A clean copy and audit each print `[]`. Both commands verify the copied database and check referenced artifacts against their sizes and SHA-256 hashes. Missing or corrupt files prevent publication. Orphan files are retained in the copy and reported with exit status 1. An interrupted publication is marked incomplete and the launcher rejects it. Repeat the restore to a fresh destination after resolving the cause. Review an audit before using the restored store. Reopen a known run by its original URL and check its coverage, snapshots and JSON export.

Before an upgrade, verify a backup with the current version. Copy commands preserve the source database schema, including v1. Opening a v1 or v2 copy with the current launcher or its standalone reconcile command migrates it to v3. This adds local decision traces. Backups preserve and audit these records. SwarmLab v1.0.0 cannot open a migrated store. Install and build the target revision in a separate checkout, start it against a verified restored copy, and check a known run and a fresh sample. Use the verified copy for the upgraded lab. For rollback, restore the pre-upgrade backup to a new directory, then use the previous locked checkout to audit and open that restoration.

Storage is retained until the operator removes an offline store. Completed and partial runs, checkpoints and exports worth keeping belong in your retention plan. Keep at least one verified pre-upgrade backup on a separate volume and choose an archive schedule based on the value and size of the runs. Preserve the database and managed files as a unit. Keep CSV and JSON exports alongside the study provenance when sharing results.

If startup reports an occupied port, select a free port with `--port`. If it reports an existing supervisor, shut down the other server or select a separate data directory. For permission or disk-space errors, use a writable local volume with sufficient space. After an unexpected shutdown, reopen the original store so startup can reconcile interrupted runs, then stop it cleanly before copying. [Recovery behavior](DATA_MODEL.md#publication-and-recovery)

## Build local artifacts

A local distribution consists of the built frontend directory and the Python wheel. The source distribution is useful for rebuilding the wheel. Build from the same revision for both sides:

```text
uv sync --project backend --locked
uv --directory backend build --no-build-isolation
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend --no-sync python scripts/package_smoke.py --out artifacts/candidate
```

Use a new output directory. The smoke builds the wheel from the source distribution and packs it with the browser build and hashed runtime requirements. It extracts the ZIP, installs it into a separate environment and starts the app from a disposable directory. It reproduces two seeded runs, restores both from backup, audits the checkpoint and checks the export. Passing runs retain the tested ZIP, wheel, source distribution and SHA-256 manifest when you specify `--out`. This command has no publishing step.

### Dependency attribution inputs

The backend and frontend locks identify the exact versions. For the backend runtime, use `uv tree --project backend --locked --no-dev` and the installed wheel metadata and license files. The runtime packages declare these identifiers:

| Declared license | Runtime packages |
| --- | --- |
| MIT | annotated-doc, annotated-types, anyio, FastAPI, h11, Pydantic, pydantic-core, typing-inspection |
| BSD-3-Clause | Click, idna, Starlette, Uvicorn, websockets |
| Apache-2.0 | opentelemetry-api |
| PSF-2.0 | typing-extensions |

For the browser runtime, React, React DOM and scheduler declare MIT in `frontend/package-lock.json`. Use `npm --prefix frontend ls --omit=dev --all` and the upstream package license files as attribution inputs. The locks also track build and test dependencies. If those tools are distributed with an artifact, include their license files in the release review.

The lab ships [browser notices](../frontend/public/THIRD_PARTY_NOTICES.txt) alongside the built assets. The [offline replay](demo/README.md) embeds the three React runtime notices. Python dependencies install separately. The [release notes](releases/v1.2.0.md#distribution-and-support) list attribution and support resources.

## Research artifacts

Use the seed and policy recorded in an export to reproduce an interactive run. For the frozen held-out study, use the separate `study-v1` Git branch in the clean distribution. It preserves the backend source tree from `9ec4967`. The [held-out reproduction guide](../research/EVALUATION_V1.md#provenance-and-reproduction) gives the procedure and identities.
