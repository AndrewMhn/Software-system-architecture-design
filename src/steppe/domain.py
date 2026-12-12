from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

Position = tuple[float, float]
Ring = tuple[Position, ...]


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class ResultNotFound(Exception):
    pass


class ResultNotReady(Exception):
    pass


@dataclass(frozen=True)
class SteppeContour:
    id: UUID
    rings: tuple[Ring, ...]


@dataclass(frozen=True)
class AnalysisResult:
    id: UUID
    status: RunStatus
    source_image_id: UUID
    model_version_id: UUID
    data_origin: str
    parameters: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None
    contours: tuple[SteppeContour, ...]

    def ensure_exportable(self) -> None:
        if self.status != RunStatus.READY or self.finished_at is None:
            raise ResultNotReady("Обработка ещё не завершена успешно. Выгрузка недоступна.")


@dataclass(frozen=True)
class ExportDocument:
    body: bytes
    filename: str
    media_type: str
