import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from steppe.application import ExportService
from steppe.domain import ResultNotFound, ResultNotReady

logger = logging.getLogger(__name__)


def create_app(service: ExportService, engine: Engine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if engine is not None:
            engine.dispose()

    app = FastAPI(title="Экспорт степных участков", lifespan=lifespan)

    def domain_error(status_code: int) -> Callable:
        async def handler(request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, status_code=status_code)
        return handler

    app.add_exception_handler(ResultNotFound, domain_error(404))
    app.add_exception_handler(ResultNotReady, domain_error(409))

    @app.exception_handler(SQLAlchemyError)
    async def database_unavailable(request: Request, exc: SQLAlchemyError):
        logger.error("Ошибка чтения результата", exc_info=exc)
        return JSONResponse(
            {"detail": "Хранилище результатов недоступно. Повторите запрос позже."},
            status_code=503,
        )

    @app.get("/health")
    def health():
        if engine is not None:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/results/{run_id}/geojson")
    def export_geojson(run_id: UUID):
        document = service.export(run_id)
        return Response(
            document.body,
            media_type=document.media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{document.filename}"',
                "Cache-Control": "no-store",
            },
        )

    return app
