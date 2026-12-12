from typing import Mapping, Protocol
from uuid import UUID

from steppe.domain import AnalysisResult, ExportDocument, SteppeContour


class ResultReader(Protocol):
    def find(self, run_id: UUID) -> AnalysisResult | None:
        """Вернуть снимок результата, включая пустой набор контуров, либо None."""
        ...


class AreaCalculator(Protocol):
    def calculate_m2(self, contour: SteppeContour) -> float: ...


class ExportEncoder(Protocol):
    def encode(
        self, result: AnalysisResult, areas: Mapping[UUID, float]
    ) -> ExportDocument: ...
