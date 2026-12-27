"""ASGI entry point for the local SwarmLab service and run supervisor."""

import asyncio
import re
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request, WebSocket
from fastapi import Path as PathParameter
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.websockets import WebSocketDisconnect

from swarmlab.simulation.checkpoints import MAX_CHECKPOINT_BYTES
from swarmlab.storage import repository as storage
from swarmlab.storage.artifacts import MAX_SNAPSHOT_BYTES, ArtifactUnavailable
from swarmlab.storage.locking import own_data_directory
from swarmlab.storage.paths import default_data_dir
from swarmlab.storage.repository import (
    Conflict,
    IncompatibleCheckpoint,
    NotFound,
    QueueFull,
    Repository,
    SnapshotBudgetExceeded,
)

from . import runner, stream
from .boundary import ApiProblem, LocalBoundary, error_response, local_origins
from .comparison import MAX_COMPARISON_BYTES, CompareRuns, ComparisonResult
from .decisions import DecisionComparison, HeadToHead, Pair
from .exports import MAX_EXPORT_BYTES, ExportFormat
from .models import (
    ID_PATTERN,
    CheckpointView,
    CreateExperiment,
    ErrorEnvelope,
    ExperimentView,
    ExportManifest,
    FieldError,
    LibraryExperimentView,
    LibraryRunView,
    LocalLimits,
    MetricView,
    MissingTrace,
    Page,
    RunCatalogView,
    RunExport,
    RunView,
    SnapshotView,
    StartRun,
    TracePage,
    TraceUsage,
)
from .runner import RunSupervisor
from .service import MAX_SNAPSHOT_PAGE_BYTES, ExperimentService
from .stream import SEND_TIMEOUT, stream_run

ResourceID = Annotated[str, PathParameter(pattern=ID_PATTERN)]
Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query(min_length=1, max_length=180)]
MAX_CONCURRENT_EXPORTS = 2
MAX_CONCURRENT_COMPARISONS = 2


def create_app(
    data_dir: Path | None = None, *, allowed_origins: tuple[str, ...] | None = None
) -> FastAPI:
    root = default_data_dir() if data_dir is None else data_dir
    ready: ExperimentService | None = None
    service_lock = Lock()
    export_limit = MAX_CONCURRENT_EXPORTS
    comparison_limit = MAX_CONCURRENT_COMPARISONS
    export_slots = BoundedSemaphore(export_limit)
    comparison_slots = BoundedSemaphore(comparison_limit)
    active_subscribers = 0

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal ready
        with own_data_directory(root):
            repository = Repository(root)
            supervisor = RunSupervisor(repository)
            supervisor.start()
            ready = ExperimentService(repository)
            try:
                yield
            finally:
                await run_in_threadpool(supervisor.close)
                ready = None

    application = FastAPI(
        title="SwarmLab",
        version=version("swarmlab"),
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    application.add_middleware(LocalBoundary, origins=local_origins(allowed_origins))
    _install_error_handlers(application)
    router = APIRouter(
        prefix="/api",
        responses={
            403: {
                "model": ErrorEnvelope,
                "description": "Local HTTP policy denied the request",
            },
            404: {"model": ErrorEnvelope, "description": "Resource was not found"},
            422: {"model": ErrorEnvelope, "description": "Invalid fields or cursor"},
            500: {"model": ErrorEnvelope, "description": "Unexpected service failure"},
            503: {
                "model": ErrorEnvelope,
                "description": "Local storage is unavailable",
            },
        },
    )

    def service() -> ExperimentService:
        nonlocal ready
        with service_lock:
            if ready is None:
                ready = ExperimentService(Repository(root))
            return ready

    async def export_slot() -> AsyncIterator[None]:
        if not export_slots.acquire(blocking=False):
            raise ApiProblem(
                429,
                "export_busy",
                "Two exports are already in progress. Try again shortly.",
            )
        try:
            yield
        finally:
            export_slots.release()

    async def comparison_slot() -> AsyncIterator[None]:
        if not comparison_slots.acquire(blocking=False):
            raise ApiProblem(
                429,
                "comparison_busy",
                "Two comparisons are already in progress. Try again shortly.",
            )
        try:
            yield
        finally:
            comparison_slots.release()

    @router.post(
        "/experiments",
        status_code=201,
        responses={400: {"model": ErrorEnvelope}, 413: {"model": ErrorEnvelope}},
    )
    def create_experiment(
        command: CreateExperiment, api: ExperimentService = Depends(service)
    ) -> ExperimentView:
        return api.create_experiment(command)

    @router.get("/experiments")
    def list_experiments(
        limit: Limit = 50,
        cursor: Cursor = None,
        archived: bool = False,
        q: Annotated[str, Query(max_length=120)] = "",
        api: ExperimentService = Depends(service),
    ) -> Page[ExperimentView]:
        return api.experiments(limit, cursor, archived=archived, name_filter=q.strip())

    @router.get("/experiments/{experiment_id}")
    def get_experiment(
        experiment_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> LibraryExperimentView:
        return api.library_experiment(experiment_id)

    @router.put("/experiments/{experiment_id}", status_code=201)
    def revise_experiment(
        experiment_id: ResourceID,
        command: CreateExperiment,
        api: ExperimentService = Depends(service),
    ) -> LibraryExperimentView:
        return api.revise_experiment(experiment_id, command)

    @router.delete("/experiments/{experiment_id}", status_code=204)
    def delete_experiment(
        experiment_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> Response:
        api.remove_experiment(experiment_id)
        return Response(status_code=204)

    @router.post("/experiments/{experiment_id}/archive", status_code=204)
    def archive_experiment(
        experiment_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> Response:
        api.remove_experiment(experiment_id, archive=True)
        return Response(status_code=204)

    @router.get("/experiments/{experiment_id}/runs")
    def list_experiment_runs(
        experiment_id: ResourceID,
        limit: Limit = 50,
        cursor: Cursor = None,
        api: ExperimentService = Depends(service),
    ) -> Page[LibraryRunView]:
        return api.library_runs(experiment_id, limit, cursor)

    @router.post(
        "/experiments/{experiment_id}/runs",
        status_code=202,
        responses={
            400: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            413: {"model": ErrorEnvelope},
            429: {"model": ErrorEnvelope},
        },
    )
    def start_run(
        experiment_id: ResourceID,
        command: StartRun,
        api: ExperimentService = Depends(service),
    ) -> RunView:
        return api.start_run(experiment_id, command)

    @router.post("/experiments/{experiment_id}/head-to-head", status_code=202)
    def head_to_head(
        experiment_id: ResourceID,
        command: HeadToHead,
        api: ExperimentService = Depends(service),
    ) -> Pair:
        return api.head_to_head(experiment_id, command)

    @router.post(
        "/comparisons/decisions",
        dependencies=[Depends(comparison_slot, scope="request")],
    )
    def decision_comparison(
        command: Pair, response: Response, api: ExperimentService = Depends(service)
    ) -> DecisionComparison:
        response.headers["Cache-Control"] = "no-store"
        return api.decision_comparison(command)

    @router.get("/runs/{run_id}/snapshot-at")
    def snapshot_at(
        run_id: ResourceID,
        tick: Annotated[int, Query(ge=0, lt=10000)],
        api: ExperimentService = Depends(service),
    ) -> dict[str, SnapshotView | None]:
        return {"snapshot": api.snapshot_at(run_id, tick)}

    @router.get("/runs")
    def list_runs(
        limit: Limit = 50,
        cursor: Cursor = None,
        q: Annotated[str, Query(max_length=120)] = "",
        api: ExperimentService = Depends(service),
    ) -> Page[RunCatalogView]:
        return api.run_catalog(limit, cursor, name_filter=q.strip())

    @router.get("/runs/{run_id}/catalog-entry")
    def get_run_catalog_entry(
        run_id: ResourceID,
        api: ExperimentService = Depends(service),
    ) -> RunCatalogView:
        return api.run_catalog_entry(run_id)

    @router.get("/runs/{run_id}")
    def get_run(
        run_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> RunView:
        return api.run(run_id)

    @router.post("/runs/{run_id}/cancel", responses={413: {"model": ErrorEnvelope}})
    def cancel_run(
        run_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> RunView:
        return api.cancel(run_id)

    @router.get(
        "/runs/{run_id}/trace",
        response_model=TracePage | MissingTrace,
        response_model_exclude_unset=True,
    )
    def get_trace(
        run_id: ResourceID,
        response: Response,
        tick: Annotated[int | None, Query(ge=0, lt=10000)] = None,
        api: ExperimentService = Depends(service),
    ) -> dict[str, object]:
        response.headers["Cache-Control"] = "no-store"
        return api.trace(run_id, tick)

    @router.delete("/runs/{run_id}/trace", status_code=204)
    def delete_trace(
        run_id: ResourceID, api: ExperimentService = Depends(service)
    ) -> Response:
        api.delete_trace(run_id)
        return Response(status_code=204)

    @router.get("/settings/traces", response_model=TraceUsage)
    def trace_usage(api: ExperimentService = Depends(service)) -> dict[str, int]:
        return api.trace_usage()

    @router.get("/runs/{run_id}/metrics")
    def list_metrics(
        run_id: ResourceID,
        limit: Limit = 50,
        cursor: Cursor = None,
        api: ExperimentService = Depends(service),
    ) -> Page[MetricView]:
        return api.metrics(run_id, limit, cursor)

    @router.get("/runs/{run_id}/results")
    def get_results(
        run_id: ResourceID,
        response: Response,
        api: ExperimentService = Depends(service),
    ) -> ExportManifest:
        response.headers["Cache-Control"] = "no-store"
        return api.results(run_id)

    @router.get(
        "/runs/{run_id}/export",
        response_class=Response,
        dependencies=[Depends(export_slot, scope="request")],
        responses={
            200: {
                "model": RunExport,
                "content": {"text/csv": {"schema": {"type": "string"}}},
                "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
            },
            409: {
                "model": ErrorEnvelope,
                "description": "Run results revision is unavailable",
            },
            413: {"model": ErrorEnvelope, "description": "Export exceeds 48 MiB"},
            429: {
                "model": ErrorEnvelope,
                "description": "All export slots are occupied",
            },
        },
    )
    def export_run(
        run_id: ResourceID,
        format: Annotated[ExportFormat, Query()],
        revision: Annotated[
            str | None, Query(max_length=2048, pattern=r"^[A-Za-z0-9_-]+$")
        ] = None,
        api: ExperimentService = Depends(service),
    ) -> Response:
        return api.export(run_id, format, revision)

    @router.get("/runs/{run_id}/snapshots", response_model=Page[SnapshotView])
    def list_snapshots(
        run_id: ResourceID,
        limit: Limit = 50,
        cursor: Cursor = None,
        api: ExperimentService = Depends(service),
    ) -> Response:
        return api.snapshots(run_id, limit, cursor)

    @router.post(
        "/comparisons",
        response_class=Response,
        dependencies=[Depends(comparison_slot, scope="request")],
        responses={
            200: {"model": ComparisonResult},
            400: {"model": ErrorEnvelope},
            409: {
                "model": ErrorEnvelope,
                "description": "Incompatible measurement or scenario versions",
            },
            413: {
                "model": ErrorEnvelope,
                "description": "Comparison exceeds its size budget",
            },
            429: {
                "model": ErrorEnvelope,
                "description": "All comparison slots are occupied",
            },
        },
    )
    def compare(
        command: CompareRuns, api: ExperimentService = Depends(service)
    ) -> Response:
        return api.compare(command)

    @router.get("/settings/limits")
    def local_limits() -> LocalLimits:
        return LocalLimits(
            active_workers=1,
            queued_runs=storage.MAX_QUEUED_RUNS,
            worker_timeout_seconds=int(runner.RUN_TIMEOUT),
            snapshots_per_run=storage.MAX_RUN_SNAPSHOTS,
            snapshot_bytes=MAX_SNAPSHOT_BYTES,
            snapshot_bytes_per_run=storage.MAX_RUN_SNAPSHOTS * MAX_SNAPSHOT_BYTES,
            snapshot_page_bytes=MAX_SNAPSHOT_PAGE_BYTES,
            checkpoint_bytes=MAX_CHECKPOINT_BYTES,
            subscribers=stream.MAX_SUBSCRIBERS,
            updates_per_second=int(1 / stream.UPDATE_INTERVAL),
            stream_frame_bytes=stream.MAX_FRAME_BYTES,
            exports_in_flight=export_limit,
            export_bytes=MAX_EXPORT_BYTES,
            comparisons_in_flight=comparison_limit,
            comparison_bytes=MAX_COMPARISON_BYTES,
        )

    @router.get("/checkpoints")
    def list_checkpoints(
        limit: Limit = 50,
        cursor: Cursor = None,
        api: ExperimentService = Depends(service),
    ) -> Page[CheckpointView]:
        return api.checkpoints(limit, cursor)

    @application.websocket("/ws/runs/{run_id}")
    async def watch_run(socket: WebSocket, run_id: str) -> None:
        nonlocal active_subscribers
        if not re.fullmatch(ID_PATTERN, run_id):
            await socket.close(code=1008)
            return
        if active_subscribers >= stream.MAX_SUBSCRIBERS:
            await socket.close(code=1013)
            return
        active_subscribers += 1
        try:
            api = await run_in_threadpool(service)
            await run_in_threadpool(api.run, run_id)
            await asyncio.wait_for(socket.accept(), SEND_TIMEOUT)
            await stream_run(socket, api, run_id)
        except NotFound:
            await socket.close(code=1008)
        except TimeoutError, WebSocketDisconnect, OSError:
            return
        except sqlite3.Error:
            await socket.close(code=1011)
        finally:
            active_subscribers -= 1

    application.include_router(router)
    return application


def _install_error_handlers(application: FastAPI) -> None:
    @application.exception_handler(ApiProblem)
    async def problem(_: Request, exc: ApiProblem) -> JSONResponse:
        return error_response(exc.status, exc.code, str(exc))

    @application.exception_handler(RequestValidationError)
    async def invalid_fields(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            FieldError(
                field=".".join(map(str, item["loc"]))[:160],
                code=item["type"],
                message=item["msg"]
                if item["type"]
                in ("invalid_scenario", "invalid_run_mode", "duplicate_run")
                else None,
            )
            for item in exc.errors()[:20]
        ]
        return error_response(
            422, "invalid_request", "Request validation failed.", fields=fields
        )

    @application.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound) -> JSONResponse:
        return error_response(404, "not_found", str(exc))

    @application.exception_handler(Conflict)
    async def conflict(_: Request, exc: Conflict) -> JSONResponse:
        code = (
            "incompatible_checkpoint"
            if isinstance(exc, IncompatibleCheckpoint)
            else "run_conflict"
        )
        return error_response(409, code, str(exc))

    @application.exception_handler(QueueFull)
    async def queue_full(_: Request, exc: QueueFull) -> JSONResponse:
        return error_response(429, "queue_full", str(exc))

    @application.exception_handler(SnapshotBudgetExceeded)
    async def snapshot_budget(_: Request, exc: SnapshotBudgetExceeded) -> JSONResponse:
        return error_response(422, "snapshot_budget_exceeded", str(exc))

    @application.exception_handler(ArtifactUnavailable)
    async def artifact_unavailable(
        _: Request, exc: ArtifactUnavailable
    ) -> JSONResponse:
        return error_response(
            503, "artifact_unavailable", "A committed artifact is unavailable."
        )

    @application.exception_handler(sqlite3.Error)
    @application.exception_handler(OSError)
    async def storage_unavailable(_: Request, exc: Exception) -> JSONResponse:
        return error_response(
            503, "storage_unavailable", "Local storage is unavailable."
        )

    @application.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        message = (
            "Resource was not found."
            if exc.status_code == 404
            else "HTTP request failed."
        )
        code = {400: "invalid_body", 404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error"
        )
        return error_response(exc.status_code, code, message, headers=exc.headers)

    @application.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        return error_response(500, "internal_error", "Unexpected service failure.")


app = create_app()
