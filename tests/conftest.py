import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from steppe.adapters.database import Base, RepositoryAdapter
from steppe.seed import seed_demo


@pytest.fixture(scope="session")
def db_engine():
    # Удаляется только созданная этим запуском отдельная схема, не данные приложения.
    schema = "lab3_test_" + uuid4().hex
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(isolated)
        seed_demo(isolated)
        yield isolated
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture
def repository(db_engine):
    return RepositoryAdapter(db_engine)
