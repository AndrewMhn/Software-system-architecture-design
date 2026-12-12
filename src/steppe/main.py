import os

from sqlalchemy import create_engine

from steppe.adapters.database import RepositoryAdapter
from steppe.adapters.geojson import GeoJsonAdapter
from steppe.adapters.spatial import SpatialService
from steppe.api import create_app
from steppe.application import ExportService, QueryService

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
app = create_app(
    ExportService(QueryService(RepositoryAdapter(engine)), SpatialService(), GeoJsonAdapter()),
    engine,
)
