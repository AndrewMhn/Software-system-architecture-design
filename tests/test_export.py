from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from geoalchemy2 import Geography
from geoalchemy2.shape import from_shape
from shapely.geometry import Polygon
from sqlalchemy import cast, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from steppe.adapters.database import AnalysisRunRow, SteppeContourRow
from steppe.adapters.geojson import GeoJsonAdapter
from steppe.adapters.spatial import SpatialService
from steppe.api import create_app
from steppe.application import ExportService, QueryService
from steppe.domain import AnalysisResult, ExportDocument, ResultNotReady, RunStatus, SteppeContour
from steppe.seed import EMPTY_ID, IMAGE_ID, MODEL_ID, READY_ID, RUNNING_ID, seed_demo

MISSING_ID = UUID(int=999)


class MemoryResultReader:
    """Тестовая реализация того же контракта чтения, без подключения к БД."""
    def __init__(self, results):
        self.results = {result.id: result for result in results}

    def find(self, run_id):
        return self.results.get(run_id)


def build_service(reader, encoder=None):
    return ExportService(QueryService(reader), SpatialService(), encoder or GeoJsonAdapter())


@pytest.fixture
def client(repository):
    with TestClient(create_app(build_service(repository))) as client:
        yield client


@pytest.mark.parametrize("reader_kind", ["postgres", "memory"])
@pytest.mark.parametrize("run_id,expected_status,count", [
    (READY_ID, RunStatus.READY, 2),
    (EMPTY_ID, RunStatus.READY, 0),
    (RUNNING_ID, RunStatus.RUNNING, 0),
    (MISSING_ID, None, 0),
])
def test_result_reader_contract(repository, reader_kind, run_id, expected_status, count):
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    contour = SteppeContour(uuid4(), (((56.9,57.4),(56.91,57.4),(56.91,57.41),(56.9,57.4)),))
    memory = MemoryResultReader([
        AnalysisResult(READY_ID, RunStatus.READY, IMAGE_ID, MODEL_ID, "synthetic", {}, now, now,
                       (contour, replace(contour, id=uuid4()))),
        AnalysisResult(EMPTY_ID, RunStatus.READY, IMAGE_ID, MODEL_ID, "synthetic", {}, now, now, ()),
        AnalysisResult(RUNNING_ID, RunStatus.RUNNING, IMAGE_ID, MODEL_ID, "synthetic", {}, now, None, ()),
    ])
    reader = repository if reader_kind == "postgres" else memory
    result = reader.find(run_id)
    if expected_status is None:
        assert result is None
    else:
        assert isinstance(result, AnalysisResult)
        assert result.id == run_id
        assert result.status == expected_status
        assert len(result.contours) == count


def test_http_download_contains_coordinates_areas_and_provenance(client):
    response = client.get(f"/api/results/{READY_ID}/geojson")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/geo+json"
    assert f'steppe-{READY_ID}.geojson' in response.headers["content-disposition"]
    document = response.json()
    assert document["type"] == "FeatureCollection"
    assert len(document["features"]) == 2
    assert document["metadata"]["source_image_id"] == str(IMAGE_ID)
    assert document["metadata"]["model_version_id"] == str(MODEL_ID)
    assert document["metadata"]["data_origin"] == "synthetic"
    assert document["metadata"]["parameters"]["recognition_performed"] is False
    assert "crs" not in document
    for feature in document["features"]:
        assert feature["id"] == feature["properties"]["contour_id"]
        assert feature["properties"]["area_m2"] > 0
        ring = feature["geometry"]["coordinates"][0]
        assert ring[0] == ring[-1]
        assert 56 < ring[0][0] < 58  # долгота первой, широта второй
        assert 57 < ring[0][1] < 58
        assert Polygon(ring).exterior.is_ccw
    rings = document["features"][1]["geometry"]["coordinates"]
    assert len(rings) == 2
    assert not Polygon(rings[1]).exterior.is_ccw


def test_successful_empty_result_is_not_an_error(client):
    response = client.get(f"/api/results/{EMPTY_ID}/geojson")
    assert response.status_code == 200
    assert response.json()["features"] == []


@pytest.mark.parametrize("run_id,status", [(MISSING_ID,404), (RUNNING_ID,409), ("bad-id",422)])
def test_http_errors_do_not_download_partial_file(client, run_id, status):
    response = client.get(f"/api/results/{run_id}/geojson")
    assert response.status_code == status
    assert "detail" in response.json()
    assert "content-disposition" not in response.headers


@pytest.mark.parametrize("status", [RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.FAILED])
def test_only_ready_result_is_exportable(repository, status):
    result = replace(repository.find(READY_ID), status=status)
    with pytest.raises(ResultNotReady):
        result.ensure_exportable()


def test_ready_result_without_finish_time_is_not_exportable(repository):
    result = replace(repository.find(READY_ID), finished_at=None)
    with pytest.raises(ResultNotReady):
        result.ensure_exportable()


def test_area_matches_postgis_geography_and_accounts_for_hole(db_engine, repository):
    with Session(db_engine) as session:
        expected = dict(session.execute(select(
            SteppeContourRow.id,
            func.ST_Area(cast(SteppeContourRow.geometry, Geography("POLYGON", srid=4326))),
        )).all())
    contours = repository.find(READY_ID).contours
    for contour in contours:
        assert SpatialService().calculate_m2(contour) == pytest.approx(expected[contour.id], rel=1e-6)
    assert len(contours[1].rings) == 2
    assert expected[contours[1].id] < expected[contours[0].id]


def test_clockwise_exterior_has_same_positive_area(repository):
    contour = repository.find(READY_ID).contours[0]
    reversed_contour = replace(contour, rings=(tuple(reversed(contour.rings[0])),))
    spatial = SpatialService()
    assert spatial.calculate_m2(reversed_contour) == pytest.approx(spatial.calculate_m2(contour))


def test_export_is_repeatable_and_read_only(client, db_engine):
    with Session(db_engine) as session:
        before = session.scalar(select(func.count()).select_from(SteppeContourRow))
    first = client.get(f"/api/results/{READY_ID}/geojson").content
    second = client.get(f"/api/results/{READY_ID}/geojson").content
    assert first == second
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(SteppeContourRow)) == before


def test_encoder_can_be_replaced_without_changing_service(repository):
    class RecordingEncoder:
        def encode(self, result, areas):
            self.received = (result.id, len(areas))
            return ExportDocument(b"encoded", "test.bin", "application/octet-stream")
    encoder = RecordingEncoder()
    document = build_service(repository, encoder).export(READY_ID)
    assert document.body == b"encoded"
    assert encoder.received == (READY_ID, 2)


def test_database_failure_returns_503_without_internal_details():
    class UnavailableReader:
        def find(self, run_id):
            raise OperationalError("SELECT confidential_column", {}, Exception("private details"))
    with TestClient(create_app(build_service(UnavailableReader()))) as client:
        response = client.get(f"/api/results/{READY_ID}/geojson")
    assert response.status_code == 503
    assert "private details" not in response.text
    assert "content-disposition" not in response.headers


@pytest.mark.parametrize("violation", ["foreign_key", "duplicate_ordinal", "invalid_polygon", "outside_wgs84"])
def test_database_rejects_invalid_contour(db_engine, violation):
    points = [(56.9,57.4), (56.91,57.4), (56.91,57.41), (56.9,57.4)]
    if violation == "invalid_polygon":
        points = [(0,0), (1,1), (1,0), (0,1), (0,0)]
    if violation == "outside_wgs84":
        points = [(190,0), (191,0), (191,1), (190,0)]
    with Session(db_engine) as session:
        session.add(SteppeContourRow(
            id=uuid4(), run_id=MISSING_ID if violation == "foreign_key" else READY_ID,
            ordinal=1 if violation == "duplicate_ordinal" else 99,
            geometry=from_shape(Polygon(points), srid=4326),
        ))
        with pytest.raises(IntegrityError):
            session.flush()


def test_database_rejects_ready_run_without_finish_time(db_engine):
    with Session(db_engine) as session:
        session.add(AnalysisRunRow(
            id=uuid4(), source_image_id=IMAGE_ID, model_version_id=MODEL_ID,
            status="ready", parameters={}, environment={},
            created_at=datetime.now(timezone.utc), finished_at=None,
        ))
        with pytest.raises(IntegrityError):
            session.flush()


def test_seeding_again_does_not_replace_existing_data(db_engine):
    assert seed_demo(db_engine) is False
