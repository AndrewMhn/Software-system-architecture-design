import json
from typing import Mapping
from uuid import UUID

from shapely.geometry import Polygon, mapping
from shapely.geometry.polygon import orient

from steppe.domain import AnalysisResult, ExportDocument


class GeoJsonAdapter:
    def encode(
        self, result: AnalysisResult, areas: Mapping[UUID, float]
    ) -> ExportDocument:
        features = [
            {
                "type": "Feature",
                "id": str(contour.id),
                "geometry": mapping(
                    orient(Polygon(contour.rings[0], contour.rings[1:]), sign=1.0)
                ),
                "properties": {
                    "contour_id": str(contour.id),
                    "run_id": str(result.id),
                    "area_m2": round(areas[contour.id], 2),
                },
            }
            for contour in result.contours
        ]
        collection = {
            "type": "FeatureCollection",
            "features": features,
            "metadata": {
                "source_image_id": str(result.source_image_id),
                "model_version_id": str(result.model_version_id),
                "run_id": str(result.id),
                "data_origin": result.data_origin,
                "parameters": result.parameters,
                "created_at": result.created_at.isoformat(),
                "finished_at": result.finished_at.isoformat(),
            },
        }
        body = json.dumps(
            collection, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2
        ).encode("utf-8")
        return ExportDocument(body, f"steppe-{result.id}.geojson", "application/geo+json")
