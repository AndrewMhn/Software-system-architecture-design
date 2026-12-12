"""Идемпотентная загрузка искусственных примеров; распознавание не выполняется."""
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from geoalchemy2.shape import from_shape
from shapely.geometry import Polygon
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from steppe.adapters.database import (
    AnalysisRegionRow, AnalysisRunRow, Base, ModelVersionRow,
    SourceImageRow, SteppeContourRow,
)

READY_ID = UUID("00000000-0000-0000-0000-000000000001")
RUNNING_ID = UUID("00000000-0000-0000-0000-000000000002")
EMPTY_ID = UUID("00000000-0000-0000-0000-000000000003")
IMAGE_ID = UUID("00000000-0000-0000-0000-000000000010")
MODEL_ID = UUID("00000000-0000-0000-0000-000000000020")
REGION_ID = UUID("00000000-0000-0000-0000-000000000030")


def seed_demo(engine: Engine) -> bool:
    with Session(engine) as session, session.begin():
        if session.get(AnalysisRunRow, READY_ID) is not None:
            return False
        session.add_all([
            SourceImageRow(id=IMAGE_ID, name="Искусственный пример", data_origin="synthetic"),
            ModelVersionRow(id=MODEL_ID, name="Учебные метаданные: модель отсутствует",
                            version="demo-1", data_origin="synthetic"),
            AnalysisRegionRow(id=REGION_ID, name="Условная область анализа",
                geometry=from_shape(Polygon([
                    (56.90, 57.40), (56.93, 57.40), (56.93, 57.43),
                    (56.90, 57.43), (56.90, 57.40),
                ]), srid=4326)),
        ])
        session.flush()
        created = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        for run_id, status in [(READY_ID, "ready"), (RUNNING_ID, "running"), (EMPTY_ID, "ready")]:
            session.add(AnalysisRunRow(
                id=run_id, source_image_id=IMAGE_ID, model_version_id=MODEL_ID,
                region_id=REGION_ID, status=status,
                parameters={"fixture": "manual-polygons-v1", "recognition_performed": False},
                environment={"purpose": "lab3 synthetic fixture"},
                created_at=created,
                finished_at=created + timedelta(minutes=1) if status == "ready" else None,
            ))
        session.flush()
        for ordinal, x in enumerate([56.905, 56.915], start=1):
            # Второй полигон содержит отверстие: оно исключается из площади.
            exterior = [(x, 57.405), (x+.006, 57.405), (x+.006, 57.411),
                        (x, 57.411), (x, 57.405)]
            holes = [[(x+.002, 57.407), (x+.002, 57.409), (x+.004, 57.409),
                      (x+.004, 57.407), (x+.002, 57.407)]] if ordinal == 2 else []
            session.add(SteppeContourRow(
                id=UUID(int=100+ordinal), run_id=READY_ID, ordinal=ordinal,
                geometry=from_shape(Polygon(exterior, holes), srid=4326),
            ))
    return True


def main():
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        # Расширение PostGIS создаёт образ БД; таблицы — эта команда.
        Base.metadata.create_all(engine)
        inserted = seed_demo(engine)
        print("Demo data inserted." if inserted else "Demo data already exist; unchanged.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
