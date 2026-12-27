"""Translate REST commands and queries to the local repository."""

import json
from collections.abc import Iterator
from dataclasses import asdict, replace
from hashlib import sha256

from starlette.responses import Response

from swarmlab.storage.repository import Repository, RunStatus
from swarmlab.storage.traces import TracePlan

from .boundary import ApiProblem
from .comparison import MAX_COMPARISON_BYTES, CompareRuns, compare_runs
from .decisions import DecisionComparison, HeadToHead, Pair, compare_decisions, launch
from .exports import MEDIA_TYPES, ExportFormat, ResultCapture, encode_export
from .models import (
    CheckpointView,
    CreateExperiment,
    ExperimentView,
    ExportManifest,
    LibraryExperimentView,
    LibraryRunView,
    MetricView,
    Page,
    ResultCoverage,
    RunCatalogView,
    RunView,
    SnapshotView,
    StartRun,
)
from .pagination import Cursors, SignedTokens

MAX_SNAPSHOT_PAGE_BYTES = 2 * 1024 * 1024


class ExperimentService:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository
        self._cursors = Cursors()
        self._revisions = SignedTokens()

    def create_experiment(self, command: CreateExperiment) -> ExperimentView:
        return ExperimentView.model_validate(
            asdict(
                self._repository.create_experiment(
                    command.name, command.config.domain()
                )
            )
        )

    def experiment(self, experiment_id: str) -> ExperimentView:
        return ExperimentView.model_validate(
            asdict(self._repository.experiment(experiment_id))
        )

    def library_experiment(self, experiment_id: str) -> LibraryExperimentView:
        item = self._repository.library_experiment(experiment_id)
        return LibraryExperimentView.model_validate(
            {
                **asdict(item.experiment),
                "state": item.state,
                "current_experiment_id": item.current_experiment_id,
                "has_run_history": item.has_run_history,
                "active_run_id": item.active_run_id,
            }
        )

    def revise_experiment(
        self, experiment_id: str, command: CreateExperiment
    ) -> LibraryExperimentView:
        revision = self._repository.revise_experiment(
            experiment_id, command.name, command.config.domain()
        )
        return self.library_experiment(revision.id)

    def remove_experiment(self, experiment_id: str, *, archive: bool = False) -> None:
        self._repository.remove_experiment(experiment_id, archive=archive)

    def experiments(
        self,
        limit: int,
        cursor: str | None,
        *,
        archived: bool = False,
        name_filter: str = "",
    ) -> Page[ExperimentView]:
        scope = f"experiments:{archived}:{sha256(name_filter.encode()).hexdigest()}"
        index = self._cursors.read(cursor, scope, 0)
        rows = self._repository.experiments(
            index, limit + 1, archived=archived, name_filter=name_filter
        )
        return self._page(
            [(row.ordinal, ExperimentView.model_validate(asdict(row))) for row in rows],
            limit,
            scope,
        )

    def run_catalog(
        self, limit: int, cursor: str | None, *, name_filter: str = ""
    ) -> Page[RunCatalogView]:
        scope = f"run_catalog:{sha256(name_filter.encode()).hexdigest()}"
        before = self._cursors.read(cursor, scope, 0)
        rows = self._repository.run_catalog(before, limit + 1, name_filter=name_filter)
        return self._page(
            [(row.ordinal, RunCatalogView.model_validate(asdict(row))) for row in rows],
            limit,
            scope,
        )

    def run_catalog_entry(self, run_id: str) -> RunCatalogView:
        return RunCatalogView.model_validate(
            asdict(self._repository.run_catalog_entry(run_id))
        )

    def library_runs(
        self, experiment_id: str, limit: int, cursor: str | None
    ) -> Page[LibraryRunView]:
        scope = f"library_runs:{experiment_id}"
        index = self._cursors.read(cursor, scope, 0)
        rows = self._repository.library_runs(experiment_id, index, limit + 1)
        return self._page(
            [(row.ordinal, LibraryRunView.model_validate(asdict(row))) for row in rows],
            limit,
            scope,
        )

    def start_run(self, experiment_id: str, command: StartRun) -> RunView:
        run = self._repository.enqueue(
            experiment_id,
            command.mode,
            checkpoint_id=command.checkpoint_id,
            epsilon=command.epsilon,
            policy=command.policy,
            trace=TracePlan(
                tuple(command.trace.agents),
                command.trace.start,
                command.trace.end,
                command.trace.stride,
            )
            if command.trace
            else None,
        )
        return RunView.model_validate(asdict(run))

    def run(self, run_id: str) -> RunView:
        return RunView.model_validate(asdict(self._repository.run(run_id)))

    def decision_comparison(self, command: Pair) -> DecisionComparison:
        return compare_decisions(self._repository, command)

    def head_to_head(self, experiment_id: str, command: HeadToHead) -> Pair:
        return launch(self._repository, experiment_id, command)

    def snapshot_at(self, run_id: str, tick: int) -> SnapshotView | None:
        raw = self._repository.snapshot_at(run_id, tick)
        return SnapshotView.model_validate(raw) if raw else None

    def trace(self, run_id: str, tick: int | None) -> dict[str, object]:
        return self._repository.trace(run_id, tick)

    def trace_usage(self) -> dict[str, int]:
        return self._repository.trace_usage()

    def delete_trace(self, run_id: str) -> None:
        self._repository.delete_trace(run_id)

    def cancel(self, run_id: str) -> RunView:
        run = self._repository.finish_if_active(
            run_id, RunStatus.CANCELLED, "user_cancelled"
        )
        return RunView.model_validate(asdict(run))

    def stream_state(
        self, run_id: str, after: int
    ) -> tuple[RunView, int, SnapshotView | None]:
        run = self._repository.run(run_id)
        view = RunView.model_validate(asdict(run))
        latest = (
            None
            if run.status is RunStatus.QUEUED
            else self._repository.latest_snapshot(run, after)
        )
        if latest is None:
            return view, after, None
        tick, artifact = latest
        return (
            view,
            tick,
            SnapshotView.model_validate(self._repository.read_snapshot(artifact)),
        )

    def checkpoints(self, limit: int, cursor: str | None) -> Page[CheckpointView]:
        scope = "checkpoints"
        index = self._cursors.read(cursor, scope, 0)
        rows = self._repository.checkpoints(index, limit + 1)
        return self._page(
            [(row.ordinal, CheckpointView.model_validate(asdict(row))) for row in rows],
            limit,
            scope,
        )

    def metrics(self, run_id: str, limit: int, cursor: str | None) -> Page[MetricView]:
        scope = f"metrics/{run_id}"
        index = self._cursors.read(cursor, scope, -1)
        items = [
            (tick, MetricView.model_validate(data))
            for tick, data in self._repository.metrics(run_id, index, limit + 1)
        ]
        return self._page(items, limit, scope)

    def compare(self, command: CompareRuns) -> Response:
        payload = (
            compare_runs(self._repository, command).model_dump_json().encode("utf-8")
        )
        if len(payload) > MAX_COMPARISON_BYTES:
            raise ApiProblem(
                413,
                "comparison_too_large",
                "Comparison exceeds the response budget. Use fewer runs.",
            )
        return Response(
            payload,
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    def export(
        self, run_id: str, format: ExportFormat, revision: str | None
    ) -> Response:
        manifest = self.results(run_id, revision)
        last = manifest.coverage.last_tick
        metrics = () if last is None else self._export_metrics(run_id, last)
        filename = f"swarmlab-{run_id}.{format}"
        return Response(
            encode_export(manifest, metrics, format),
            media_type=MEDIA_TYPES[format],
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    def results(self, run_id: str, revision: str | None = None) -> ExportManifest:
        run, snapshot_count = self._repository.result_state(run_id)
        if revision is None:
            capture = ResultCapture(
                run_id=run_id,
                status=run.status,
                terminal_reason=run.terminal_reason,
                last_committed_tick=run.last_committed_tick,
                snapshot_count=snapshot_count,
                updated_at=run.updated_at,
            )
            revision = self._revisions.encode(capture.model_dump_json().encode("utf-8"))
        else:
            try:
                capture = ResultCapture.model_validate_json(
                    self._revisions.read(revision)
                )
                if capture.run_id != run_id:
                    raise ValueError("results revision belongs to another run")
            except ValueError as exc:
                raise ApiProblem(
                    409,
                    "results_changed",
                    "Results revision is unavailable. Refresh results and try again.",
                ) from exc
            run = replace(
                run,
                status=capture.status,
                terminal_reason=capture.terminal_reason,
                last_committed_tick=capture.last_committed_tick,
                updated_at=capture.updated_at,
            )
            snapshot_count = capture.snapshot_count
        last = run.last_committed_tick
        observed = 0 if last is None else last + 1
        checkpoint = (
            None
            if run.checkpoint_id is None
            else CheckpointView.model_validate(
                asdict(self._repository.checkpoint(run.checkpoint_id))
            )
        )
        return ExportManifest(
            revision=revision,
            run=RunView.model_validate(asdict(run)),
            experiment=self.experiment(run.experiment_id),
            checkpoint=checkpoint,
            coverage=ResultCoverage(
                target_ticks=run.target_ticks,
                observed_ticks=observed,
                first_tick=0 if observed else None,
                last_tick=last,
                snapshot_count=snapshot_count,
                partial=run.status is not RunStatus.COMPLETED
                or observed < run.target_ticks,
            ),
        )

    def _export_metrics(self, run_id: str, last: int) -> Iterator[MetricView]:
        tick = 0
        while tick <= last:
            rows = self._repository.metrics(run_id, tick - 1, 100, through=last)
            if not rows:
                raise ApiProblem(
                    503,
                    "results_unavailable",
                    "A committed measurement is unavailable.",
                )
            for stored_tick, data in rows:
                metric = MetricView.model_validate(data)
                if stored_tick != tick or metric.tick != tick:
                    raise ApiProblem(
                        503,
                        "results_unavailable",
                        "A committed measurement is unavailable.",
                    )
                yield metric
                tick += 1

    def snapshots(self, run_id: str, limit: int, cursor: str | None) -> Response:
        scope = f"snapshots/{run_id}"
        index = self._cursors.read(cursor, scope, -2)
        refs = self._repository.snapshots(run_id, index, limit + 1)
        prefix = b'{"schemaVersion":1,"items":['
        parts: list[bytes] = []
        size = len(prefix)
        suffix = _snapshot_suffix(None)
        for position, (tick, artifact) in enumerate(refs[:limit]):
            snapshot = SnapshotView.model_validate(
                self._repository.read_snapshot(artifact)
            )
            raw = snapshot.model_dump_json(by_alias=True).encode("utf-8")
            possible_size = size + int(bool(parts)) + len(raw)
            next_cursor = (
                self._cursors.encode(scope, tick) if position + 1 < len(refs) else None
            )
            possible_suffix = _snapshot_suffix(next_cursor)
            if possible_size + len(possible_suffix) > MAX_SNAPSHOT_PAGE_BYTES:
                if not parts:
                    raise ApiProblem(
                        503,
                        "snapshot_unavailable",
                        "Snapshot exceeds the response budget.",
                    )
                break
            parts.append(raw)
            size = possible_size
            suffix = possible_suffix
        return Response(
            prefix + b",".join(parts) + suffix, media_type="application/json"
        )

    def _page[T](self, rows: list[tuple[int, T]], limit: int, scope: str) -> Page[T]:
        next_cursor = (
            self._cursors.encode(scope, rows[limit - 1][0])
            if len(rows) > limit
            else None
        )
        return Page(items=[model for _, model in rows[:limit]], next_cursor=next_cursor)


def _snapshot_suffix(cursor: str | None) -> bytes:
    return b'],"nextCursor":' + json.dumps(cursor).encode("ascii") + b"}"
