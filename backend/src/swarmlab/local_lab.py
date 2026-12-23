"""Run the built SwarmLab frontend and API on one local origin."""

import argparse
from collections.abc import Sequence
from pathlib import Path

import uvicorn
from starlette.staticfiles import StaticFiles

from swarmlab.api.app import create_app
from swarmlab.storage.paths import default_data_dir


def local_server(
    frontend: Path, data_dir: Path, port: int, *, log_level: str = "info"
) -> uvicorn.Server:
    if not 0 <= port <= 65535:
        raise ValueError("port must be between 0 and 65535")
    frontend = frontend.resolve()
    data_dir = data_dir.resolve()
    if not (frontend / "index.html").is_file():
        raise ValueError(f"built frontend not found at {frontend}; run npm run build")
    if data_dir.is_relative_to(frontend) or frontend.is_relative_to(data_dir):
        raise ValueError("frontend and data directories must be separate")

    app = create_app(data_dir, allowed_origins=())
    app.mount("/", StaticFiles(directory=frontend, html=True))
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level=log_level,
            proxy_headers=False,
            ws_max_size=1024,
            ws_per_message_deflate=False,
            timeout_graceful_shutdown=3,
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="swarmlab-lab", description=__doc__)
    parser.add_argument("--frontend", type=Path, default=Path("frontend/dist"))
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument(
        "--port", type=int, default=8000, help="use 0 for an available port"
    )
    args = parser.parse_args(argv)
    try:
        server = local_server(args.frontend, args.data_dir, args.port)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    try:
        server.run()
    except KeyboardInterrupt:
        return 0 if server.started else 130
    return int(not server.started)


if __name__ == "__main__":
    raise SystemExit(main())
