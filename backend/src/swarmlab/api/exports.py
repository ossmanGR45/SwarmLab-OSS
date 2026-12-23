"""Encode bounded downloads from an immutable prefix of committed ticks."""

import csv
import json
from collections.abc import Iterable
from io import BytesIO, StringIO
from typing import Literal

from pydantic import BaseModel

from swarmlab.simulation.world import SEASONAL_WORLD_RULESET_VERSION
from swarmlab.storage.repository import RunStatus

from .boundary import ApiProblem
from .models import ExportManifest, MetricView

type ExportFormat = Literal["csv", "json"]

MAX_EXPORT_BYTES = 48 * 1024 * 1024
MEDIA_TYPES = {"csv": "text/csv", "json": "application/json"}
_MANIFEST = ("schemaVersion", "revision", "run", "experiment", "checkpoint", "coverage")
_RATIOS = ("survival", "meanEnergy", "resourceEfficiency", "cumulativeReward")
_RATIO_FIELDS = ("value", "numerator", "denominator", "undefinedReason")
_WEALTH_FIELDS = ("median", "gini", "count", "undefinedReason")
_METRICS = (
    "metricSchemaVersion",
    "rewardVersion",
    "tick",
    "medianWealth",
    "gini",
    "tradeFood",
    "tradeCredits",
    "foodRegenerated",
    "rewardComponents",
    "activeEventIds",
)


class ResultCapture(BaseModel):
    run_id: str
    status: RunStatus
    terminal_reason: str | None
    last_committed_tick: int | None
    snapshot_count: int
    updated_at: str


def encode_export(
    manifest: ExportManifest, metrics: Iterable[MetricView], format: ExportFormat
) -> bytes:
    output = BytesIO()

    def write(text: str) -> None:
        encoded = text.encode("utf-8")
        if output.tell() + len(encoded) > MAX_EXPORT_BYTES:
            raise ApiProblem(
                413, "export_too_large", "Results exceed the export size limit."
            )
        output.write(encoded)

    if format == "json":
        write(manifest.model_dump_json()[:-1] + ',"metrics":[')
        for index, metric in enumerate(metrics):
            if index:
                write(",")
            write(metric.model_dump_json())
        write("]}")
    else:
        line = StringIO(newline="")
        writer = csv.writer(line)

        def row(values: Iterable[object]) -> None:
            writer.writerow(map(_csv_cell, values))
            write(line.getvalue())
            line.seek(0)
            line.truncate()

        groups: list[tuple[str, tuple[str, ...]]] = [
            (ratio, _RATIO_FIELDS) for ratio in _RATIOS
        ]
        groups.append(("survivorWealth", _WEALTH_FIELDS))
        if (
            manifest.experiment.config.world_ruleset_version
            >= SEASONAL_WORLD_RULESET_VERSION
        ):
            groups.append(
                (
                    "regrowth",
                    (
                        "decisions",
                        "localFood",
                        "moves",
                        "lowEnergy",
                        "missedMeals",
                        "westStock",
                        "eastStock",
                    ),
                )
            )
        flattened = [f"{group}.{field}" for group, fields in groups for field in fields]
        row(["rowType", "runId", *_MANIFEST, *_METRICS, *flattened])
        metadata = manifest.model_dump(mode="json")
        row(
            [
                "manifest",
                manifest.run.id,
                *(metadata[key] for key in _MANIFEST),
                *([None] * (len(_METRICS) + len(flattened))),
            ]
        )
        for metric in metrics:
            values = metric.model_dump(mode="json")
            values["metricSchemaVersion"] = values["schemaVersion"]
            row(
                [
                    "metric",
                    manifest.run.id,
                    *([None] * len(_MANIFEST)),
                    *(values[key] for key in _METRICS),
                    *(
                        (values.get(group) or {}).get(field)
                        for group, fields in groups
                        for field in fields
                    ),
                ]
            )

    return output.getvalue()


def _csv_cell(value: object) -> object:
    if isinstance(value, (dict, list)):
        return json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
    if isinstance(value, str) and (
        value.startswith(("'", "\t", "\r", "\n"))
        or value.lstrip()[:1] in {"=", "+", "-", "@", "＝", "＋", "－", "＠"}
    ):
        return "'" + value
    return value
