from uuid import UUID

from steppe.domain import AnalysisResult, ExportDocument, ResultNotFound
from steppe.ports import AreaCalculator, ExportEncoder, ResultReader


class QueryService:
    def __init__(self, reader: ResultReader):
        self.reader = reader

    def get_ready_result(self, run_id: UUID) -> AnalysisResult:
        result = self.reader.find(run_id)
        if result is None:
            raise ResultNotFound("Результат с таким идентификатором не найден.")
        result.ensure_exportable()
        return result


class ExportService:
    def __init__(
        self, query: QueryService, spatial: AreaCalculator, encoder: ExportEncoder
    ):
        self.query = query
        self.spatial = spatial
        self.encoder = encoder

    def export(self, run_id: UUID) -> ExportDocument:
        result = self.query.get_ready_result(run_id)
        areas = {
            contour.id: self.spatial.calculate_m2(contour)
            for contour in result.contours
        }
        return self.encoder.encode(result, areas)
