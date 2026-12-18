
"""Integration tests for importing generated Turtle data into Neo4j."""

import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import LiteralString

import pytest
from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError, ServiceUnavailable
from sqlalchemy import create_engine

from biokb_obo.db import manager
from biokb_obo.neo4j import neo4j_importer
from biokb_obo.rdf.turtle import TurtleCreator

COMPOSE_FILE = Path(__file__).resolve().parent.parent / "podman-compose.test.yml"
NEO4J_URI = "bolt://127.0.0.1:17687"
NEO4J_AUTH = ("neo4j", "testpassword")
FILE_NAME = "test.owl"
TEST_OWL_FILEPATH = Path(__file__).resolve().parent / "data" / FILE_NAME


def _compose_command() -> list[str]:
    """Build the available Podman Compose command for test services."""
    if shutil.which("podman-compose"):
        return ["podman-compose", "-f", str(COMPOSE_FILE)]
    if shutil.which("podman"):
        return ["podman", "compose", "-f", str(COMPOSE_FILE)]
    pytest.skip("Neither podman-compose nor podman is available in PATH.")


def _wait_for_neo4j() -> None:
    """Wait until Neo4j accepts authenticated Bolt connections."""
    deadline = time.monotonic() + 120.0
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        try:
            with GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver:
                driver.verify_connectivity()
            return
        except (Neo4jError, OSError, ServiceUnavailable) as exc:
            last_error = exc
            time.sleep(1.0)
    pytest.fail(f"Neo4j did not become ready in time: {last_error}")


@pytest.fixture(scope="module")
def neo4j_service() -> Iterator[None]:
    """Start only the Neo4j test service and stop it after this module."""
    compose_command = _compose_command()
    try:
        subprocess.run([*compose_command, "up", "-d", "neo4j-test"], check=True)
        _wait_for_neo4j()
        yield
    finally:
        subprocess.run([*compose_command, "stop", "neo4j-test"], check=True)


@pytest.fixture()
def imported_test_data(
    neo4j_service: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> str:
    """Import test.owl into SQLite and export it as the Neo4j input archive."""
    shutil.copyfile(TEST_OWL_FILEPATH, tmp_path / FILE_NAME)
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite'}")
    try:
        monkeypatch.setattr(manager, "DATA_FOLDER", tmp_path)
        manager.DbManager(engine).import_data(["test"], rebuild=True)

        export_path = tmp_path / "ttls"
        creator = TurtleCreator(engine)
        creator._set_ttls_folder(str(export_path))
        archive_path = creator.create_turtles(["test"])
        monkeypatch.setattr(neo4j_importer, "ZIPPED_TTLS_PATH", archive_path)
        return archive_path
    finally:
        engine.dispose()


def _run_query(query: LiteralString) -> list:
    with (
        GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver,
        driver.session() as session,
    ):
        return list(session.run(query))


def test_import_neo4j(imported_test_data: str) -> None:
    result = neo4j_importer.import_neo4j(
        neo4j_uri=NEO4J_URI,
        neo4j_user=NEO4J_AUTH[0],
        neo4j_pwd=NEO4J_AUTH[1],
    )

    assert result is True
    counts = _run_query(
        "MATCH (n:Resource) "
        "WITH count(n) AS node_count "
        "MATCH ()-[r]->() "
        "RETURN node_count, count(r) AS edge_count"
    )
    assert counts[0]["node_count"] == 13
    assert counts[0]["edge_count"] == 15

    term_count = _run_query(
        "MATCH (n:Resource:Term) RETURN count(n) AS count"
    )
    assert term_count[0]["count"] == 12

    imported_cell = _run_query(
        "MATCH (n:Resource {uri: "
        "'http://purl.obolibrary.org/obo/CL_0000000'}) "
        "RETURN n:Term AS is_term, n:OBO AS is_obo"
    )
    assert imported_cell[0]["is_term"] is True
    assert imported_cell[0]["is_obo"] is True

    imported_relation = _run_query(
        "MATCH (:Resource {uri: "
        "'http://purl.obolibrary.org/obo/OBOTEST_0000011'})"
        "-[:LOCATED_IN]->"
        "(:Resource {uri: "
        "'http://purl.obolibrary.org/obo/OBOTEST_0000001'}) "
        "RETURN count(*) AS count"
    )
    assert imported_relation[0]["count"] == 1


def test_import_neo4j_replaces_existing_graph(
    imported_test_data: str,
) -> None:
    with (
        GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver,
        driver.session() as session,
    ):
        session.run(
            "MERGE (n:Resource {uri: 'urn:test:stale'}) "
            "SET n:Term, n.Term = true"
        ).consume()

    result = neo4j_importer.import_neo4j(
        neo4j_uri=NEO4J_URI,
        neo4j_user=NEO4J_AUTH[0],
        neo4j_pwd=NEO4J_AUTH[1],
        delete_existing_graph=True,
    )

    assert result is True
    records = _run_query(
        "MATCH (n:Resource {uri: 'urn:test:stale'}) RETURN count(n) AS count"
    )
    assert records[0]["count"] == 0
