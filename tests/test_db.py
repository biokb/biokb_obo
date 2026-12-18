"""Verify ontology imports against SQLite and a containerized MySQL database."""

import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import text

from biokb_obo.api.schemas import TermSchemaForPytest
from biokb_obo.db import manager, models

DEFAULT_MYSQL_URL = "mysql+pymysql://user:password@127.0.0.1:13306/test"
FILE_NAME = "test.owl"
TEST_OWL_FILEPATH = Path(__file__).resolve().parent / "data" / FILE_NAME
COMPOSE_FILE = Path(__file__).resolve().parent.parent / "podman-compose.test.yml"
TERM_LIST_ADAPTER = TypeAdapter(list[TermSchemaForPytest])

EXPECTED_IMPORT_COUNTS: list[tuple[type[DeclarativeBase], int]] = [
    (models.Ontology, 1),
    (models.Term, 12),
    (models.Synonym, 8),
    (models.ParentChild, 11),
    (models.RelationType, 698),
    (models.Relation, 5),
    (models.Identifier, 1),
    (models.XRef, 10),
]


@pytest.fixture(scope="module", autouse=True)
def prepare_test_data(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Provide an isolated copy of the test ontology for this module."""
    data_folder = tmp_path_factory.mktemp("data")
    shutil.copyfile(TEST_OWL_FILEPATH, data_folder / FILE_NAME)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(manager, "DATA_FOLDER", data_folder)
        yield data_folder


def _compose_command() -> list[str]:
    """Build the available Podman Compose command for the test services."""
    if shutil.which("podman-compose"):
        return ["podman-compose", "-f", str(COMPOSE_FILE)]
    if shutil.which("podman"):
        return ["podman", "compose", "-f", str(COMPOSE_FILE)]
    pytest.skip("Neither podman-compose nor podman is available in PATH.")


def _wait_for_mysql(url: str) -> None:
    """Wait for MySQL to accept SQL queries, not just for its container to start."""
    engine = create_engine(url, pool_pre_ping=True)
    deadline = time.monotonic() + 90.0
    last_error: OperationalError | None = None

    try:
        while time.monotonic() < deadline:
            try:
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                return
            except OperationalError as exc:
                last_error = exc
                time.sleep(1.0)
        pytest.fail(f"MySQL did not become ready in time: {last_error}")
    finally:
        engine.dispose()


@pytest.fixture(scope="class")
def mysql_service() -> Iterator[str]:
    """Start MySQL for the requesting test class and stop it afterwards."""
    compose_command = _compose_command()
    try:
        subprocess.run([*compose_command, "up", "-d", "mysql-test"], check=True)
        url = os.environ.get("BIOKB_TEST_MYSQL_URL", DEFAULT_MYSQL_URL)
        _wait_for_mysql(url)
        yield url
    finally:
        # Stop even after setup fails; the container's tmpfs data is discarded.
        subprocess.run([*compose_command, "stop", "mysql-test"], check=True)


class _BaseImportTests:
    """Run the same imported-data assertions against each database backend."""

    dbm: manager.DbManager

    @pytest.mark.parametrize(
        ("model", "expected"),
        [
            pytest.param(model, count, id=model.__name__)
            for model, count in EXPECTED_IMPORT_COUNTS
        ],
    )
    def test_imported_row_counts(
        self, model: type[DeclarativeBase], expected: int
    ) -> None:
        with self.dbm.Session() as session:
            actual_count = session.execute(func.count(model.id)).scalar_one()  # type: ignore[attr-defined]
            assert actual_count == expected

    def test_all_term_validation(self) -> None:
        """Test ."""
        with self.dbm.Session() as session:
            terms = session.scalars(select(models.Term)).all()
            assert terms, "Expected at least one imported Term"
            try:
                TERM_LIST_ADAPTER.validate_python(terms)
            except ValidationError as exc:
                pytest.fail(f"Term schema validation failed: {exc}")

    def test_one_term(self):
        with self.dbm.Session() as session:
            term = session.scalars(
                select(models.Term).where(models.Term.name == "cell")
            ).one_or_none()
            assert term is not None, "Expected at least one imported Term"
            assert term.name == "cell"
            assert term.synonyms is not None
            assert "cytological unit" in (x.synonym for x in term.synonyms)
            assert term.identifiers is not None
            assert "OBOTEST:9990001" in (x.identifier for x in term.identifiers)
            assert term.xrefs is not None
            assert "GO" in (x.database for x in term.xrefs)


class TestSQLite(_BaseImportTests):
    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def _setup_db(cls) -> Iterator[None]:
        """Import the fixture ontology once into an in-memory database."""
        engine = create_engine("sqlite:///:memory:")
        try:
            database_manager = manager.DbManager(engine)
            database_manager.import_data(["test"], rebuild=True)
            cls.dbm = database_manager
            yield
        finally:
            engine.dispose()


class TestMySQL(_BaseImportTests):
    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def _setup_db(cls, mysql_service: str) -> Iterator[None]:
        """Import the fixture ontology once into the test MySQL database."""
        engine = create_engine(mysql_service, pool_pre_ping=True)
        try:
            database_manager = manager.DbManager(engine)
            database_manager.import_data(["test"], rebuild=True)
            cls.dbm = database_manager
            yield
        finally:
            engine.dispose()
