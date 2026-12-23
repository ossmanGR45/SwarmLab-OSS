"""Send bounded, coalesced views of committed run state."""

import asyncio
from typing import Literal

from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocket, WebSocketDisconnect

from swarmlab.storage.artifacts import ArtifactUnavailable

from .models import ErrorDetail, OutputModel, RunView, SnapshotView, Version
from .service import ExperimentService

MAX_SUBSCRIBERS = 8
UPDATE_INTERVAL = 0.25
SEND_TIMEOUT = 1.0
MAX_FRAME_BYTES = 1024 * 1024


class StreamUpdate(OutputModel):
    schema_version: Version = 1
    run_id: str
    sequence: int
    type: Literal["status", "progress", "terminal"]
    run: RunView
    snapshot: SnapshotView | None


class StreamError(OutputModel):
    schema_version: Version = 1
    run_id: str
    sequence: int
    type: Literal["error"] = "error"
    error: ErrorDetail


async def stream_run(
    socket: WebSocket, service: ExperimentService, run_id: str
) -> None:
    sequence = 1
    after = -2
    previous: RunView | None = None
    try:
        while True:
            run, after, snapshot = await run_in_threadpool(
                service.stream_state, run_id, after
            )
            if previous != run or snapshot is not None:
                frame = StreamUpdate(
                    run_id=run_id,
                    sequence=sequence,
                    type="terminal"
                    if run.status.terminal
                    else ("status" if previous is None else "progress"),
                    run=run,
                    snapshot=snapshot,
                )
                await _send_frame(socket, frame)
                sequence += 1
                previous = run
            if run.status.terminal:
                await _close(socket, 1000)
                return
            try:
                message = await asyncio.wait_for(socket.receive(), UPDATE_INTERVAL)
            except TimeoutError:
                continue
            if message["type"] != "websocket.disconnect":
                await _close(socket, 1008)
            return
    except TimeoutError:
        await _close(socket, 1013)
    except WebSocketDisconnect, OSError:
        return
    except Exception as exc:
        error = (
            ErrorDetail(
                code="artifact_unavailable",
                message="A committed artifact is unavailable.",
            )
            if isinstance(exc, ArtifactUnavailable)
            else ErrorDetail(
                code="internal_error", message="Unexpected stream failure."
            )
        )
        try:
            await _send_frame(
                socket, StreamError(run_id=run_id, sequence=sequence, error=error)
            )
        except TimeoutError, WebSocketDisconnect, OSError:
            pass
        await _close(socket, 1011)


async def _send_frame(socket: WebSocket, frame: StreamUpdate | StreamError) -> None:
    data = frame.model_dump_json(by_alias=True)
    if len(data.encode("utf-8")) > MAX_FRAME_BYTES:
        raise ValueError("A stream frame exceeds the byte limit.")
    await asyncio.wait_for(socket.send_text(data), SEND_TIMEOUT)


async def _close(socket: WebSocket, code: int) -> None:
    try:
        await asyncio.wait_for(socket.close(code), SEND_TIMEOUT)
    except TimeoutError, WebSocketDisconnect, OSError:
        pass
