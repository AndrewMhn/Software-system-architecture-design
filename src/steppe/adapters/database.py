from datetime import datetime
from uuid import UUID

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKBElement
from geoalchemy2.shape import to_shape
from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Integer, String, Text,
    UniqueConstraint, bindparam, select,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from steppe.domain import AnalysisResult, RunStatus, SteppeContour


class Base(DeclarativeBase):
    pass


class SourceImageRow(Base):
    __tablename__ = "source_images"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    data_origin: Mapped[str] = mapped_column(String(16))
    artifact_path: Mapped[str | None] = mapped_column(Text, unique=True)
    sha256: Mapped[str | None] = mapped_column(String(64))
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("data_origin IN ('synthetic', 'prepared')"),
        CheckConstraint("sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'"),
        CheckConstraint("data_origin = 'synthetic' OR (artifact_path IS NOT NULL AND sha256 IS NOT NULL)"),
    )


class ModelVersionRow(Base):
    __tablename__ = "model_versions"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(50))
    data_origin: Mapped[str] = mapped_column(String(16))
    artifact_path: Mapped[str | None] = mapped_column(Text, unique=True)
    sha256: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("name", "version"),
        CheckConstraint("data_origin IN ('synthetic', 'trained')"),
        CheckConstraint("sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'"),
        CheckConstraint("data_origin = 'synthetic' OR (artifact_path IS NOT NULL AND sha256 IS NOT NULL)"),
    )


def polygon_constraints(column: str) -> tuple[CheckConstraint, ...]:
    return (
        CheckConstraint(f"ST_IsValid({column}) AND NOT ST_IsEmpty({column})"),
        CheckConstraint(
            f"ST_XMin(Box3D({column})) >= -180 AND ST_XMax(Box3D({column})) <= 180 "
            f"AND ST_YMin(Box3D({column})) >= -90 AND ST_YMax(Box3D({column})) <= 90"
        ),
    )


class AnalysisRegionRow(Base):
    __tablename__ = "analysis_regions"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    geometry: Mapped[WKBElement] = mapped_column(Geometry("POLYGON", srid=4326))
    __table_args__ = polygon_constraints("geometry")


class AnalysisRunRow(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True)
    source_image_id: Mapped[UUID] = mapped_column(ForeignKey("source_images.id"))
    model_version_id: Mapped[UUID] = mapped_column(ForeignKey("model_versions.id"))
    region_id: Mapped[UUID | None] = mapped_column(ForeignKey("analysis_regions.id"))
    status: Mapped[str] = mapped_column(String(16))
    parameters: Mapped[dict] = mapped_column(JSONB)
    environment: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'ready', 'failed')"),
        CheckConstraint("(status IN ('ready', 'failed')) = (finished_at IS NOT NULL)"),
        CheckConstraint("finished_at IS NULL OR finished_at >= created_at"),
    )


class SteppeContourRow(Base):
    __tablename__ = "steppe_contours"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("analysis_runs.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    geometry: Mapped[WKBElement] = mapped_column(Geometry("POLYGON", srid=4326))
    __table_args__ = (
        UniqueConstraint("run_id", "ordinal"),
        CheckConstraint("ordinal > 0"),
        *polygon_constraints("geometry"),
    )


class RepositoryAdapter:
    def __init__(self, engine: Engine):
        self.engine = engine

    def find(self, run_id: UUID) -> AnalysisResult | None:
        statement = (
            select(AnalysisRunRow, SourceImageRow, SteppeContourRow)
            .join(SourceImageRow, AnalysisRunRow.source_image_id == SourceImageRow.id)
            .outerjoin(SteppeContourRow, AnalysisRunRow.id == SteppeContourRow.run_id)
            .where(AnalysisRunRow.id == bindparam("run_id"))
            .order_by(SteppeContourRow.ordinal)
        )
        with Session(self.engine) as session:
            rows = session.execute(statement, {"run_id": run_id}).all()
            if not rows:
                return None
            run, image, _ = rows[0]
            contours = []
            for _, _, row in rows:
                if row is not None:
                    polygon = to_shape(row.geometry)
                    rings = (tuple(polygon.exterior.coords),) + tuple(
                        tuple(ring.coords) for ring in polygon.interiors
                    )
                    contours.append(SteppeContour(row.id, rings))
            return AnalysisResult(
                run.id, RunStatus(run.status), run.source_image_id,
                run.model_version_id, image.data_origin, run.parameters,
                run.created_at, run.finished_at, tuple(contours),
            )
