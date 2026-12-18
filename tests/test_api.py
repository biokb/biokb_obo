"""Test the API against data imported from the local test ontology."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from biokb_obo.api import main as api_main
from biokb_obo.db import manager, tools

FILE_NAME = "test.owl"
TEST_OWL_FILEPATH = Path(__file__).resolve().parent / "data" / FILE_NAME
AUTH = (api_main.ADMIN_USERNAME, api_main.ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def api_test_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """Create one isolated database shared by DbManager and the API lifespan."""
    data_folder = tmp_path_factory.mktemp("api-data")
    shutil.copyfile(TEST_OWL_FILEPATH, data_folder / FILE_NAME)
    connection_string = f"sqlite:///{data_folder / 'test.sqlite'}"

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(manager, "DATA_FOLDER", data_folder)
        monkeypatch.setattr(tools, "CONNECTION_STR_FOR_PYTEST", connection_string)
        with TestClient(api_main.app) as client:
            yield client


@pytest.fixture(autouse=True)
def reset_test_database(api_test_env: TestClient) -> None:
    """Restore deterministic test data before every endpoint test."""
    manager.DbManager().import_data(["test"], rebuild=True)


def test_status_of_server(api_test_env: TestClient) -> None:
    response = api_test_env.get("/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "/ontologies/",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "date": None,
                        "description": (
                            "A synthetic OWL test ontology implementing all typical "
                            "node types, edge types, axioms, and OBO-in-OWL metadata "
                            "annotations found in OBO Foundry ontologies."
                        ),
                        "id": 1,
                        "iri": "http://purl.obolibrary.org/obo/obottest.owl#",
                        "license": None,
                        "name": "test",
                        "title": None,
                        "version": "2026-12-17",
                    }
                ],
            },
        ),
        (
            "/terms_by_synonym/?synonym=cellular%20unit",
            [
                {
                    "synonym_name": "cellular unit",
                    "ontologies": [
                        {
                            "term_name": "cell",
                            "term_id": 5,
                            "term_type": "exact",
                            "ontology_name": "test",
                            "ontology_id": 1,
                        }
                    ],
                }
            ],
        ),
        (
            "/ontologies/statistics/",
            [
                {
                    "ontology_id": 1,
                    "ontology_name": "test",
                    "term_count": 12,
                    "synonym_count": 8,
                    "xref_count": 10,
                }
            ],
        ),
        ("/ontology/names/suggest?name=test", ["test"]),
        (
            "/terms/?name=cell",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 5,
                        "iri": "http://purl.obolibrary.org/obo/CL_0000000",
                        "name": "cell",
                        "definition": (
                            "A material entity of anatomical origin (part of or deriving "
                            "from an organism) that has as its parts a maximally connected "
                            "cell compartment surrounded by a plasma membrane."
                        ),
                        "ontology": {"id": 1, "name": "test"},
                    }
                ],
            },
        ),
        ("/term/names/suggest?name=cell", ["cell"]),
        (
            "/parent_children/?limit=1",
            {
                "count": 11,
                "limit": 1,
                "offset": 0,
                "results": [{"id": 1, "parent_id": 7, "child_id": 1}],
            },
        ),
        (
            "/relation_types/?iri=http://purl.obolibrary.org/obo/RO_0002163",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 1,
                        "iri": "http://purl.obolibrary.org/obo/RO_0002163",
                        "name": "spatially disjoint from",
                    }
                ],
            },
        ),
        (
            "/relations/?subject_id=11",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 5,
                        "subject_id": 11,
                        "object_id": 8,
                        "relation_type_id": 29,
                    }
                ],
            },
        ),
        (
            "/synonyms/?synonym=cellular%20unit",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 1,
                        "term_id": 5,
                        "synonym": "cellular unit",
                        "type": "exact",
                    }
                ],
            },
        ),
        (
            "/identifiers/?identifier=OBOTEST:9990001",
            {
                "count": 1,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 1,
                        "term_id": 5,
                        "identifier": "OBOTEST:9990001",
                    }
                ],
            },
        ),
        (
            "/xrefs/?database=FMA&reference_id=68646",
            {
                "count": 2,
                "limit": 100,
                "offset": 0,
                "results": [
                    {
                        "id": 2,
                        "term_id": 5,
                        "database": "FMA",
                        "reference_id": "68646",
                        "uri": None,
                    },
                    {
                        "id": 9,
                        "term_id": 5,
                        "database": "FMA",
                        "reference_id": "68646",
                        "uri": None,
                    },
                ],
            },
        ),
        (
            "/xrefs_databases/?obo_names=test",
            [
                {"ontology_name": "test", "xref_database": "CALOHA", "count": 1},
                {"ontology_name": "test", "xref_database": "FMA", "count": 2},
                {"ontology_name": "test", "xref_database": "GO", "count": 1},
                {"ontology_name": "test", "xref_database": "KUPO", "count": 1},
                {"ontology_name": "test", "xref_database": "MESH", "count": 1},
                {"ontology_name": "test", "xref_database": "VHOG", "count": 1},
                {"ontology_name": "test", "xref_database": "WBbt", "count": 1},
                {"ontology_name": "test", "xref_database": "Wikipedia", "count": 1},
                {"ontology_name": "test", "xref_database": "XAO", "count": 1},
            ],
        ),
    ],
)
def test_database_endpoints(
    api_test_env: TestClient, url: str, expected: object
) -> None:
    response = api_test_env.get(url)

    assert response.status_code == 200
    assert response.json() == expected


def test_import_data(api_test_env: TestClient) -> None:
    response = api_test_env.post("/import_data/?ontologies=test", auth=AUTH)

    assert response.status_code == 200
    assert response.json() == {
        "ontologies": [],
        "relation_types": 0,
        "skipped": [
            {"obo_name": "test", "reason": "already exists and overwrite is False"}
        ],
    }


def test_export_turtles(
    api_test_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_path = tmp_path / "ttls.zip"
    with ZipFile(archive_path, "w") as archive:
        archive.writestr("test.ttl", "@prefix ex: <https://example.org/> .\n")

    requested_ontologies: list[list[str] | None] = []

    class FakeTurtleCreator:
        def create_turtles(self, obo_names: list[str] | None = None) -> str:
            requested_ontologies.append(obo_names)
            return str(archive_path)

    monkeypatch.setattr(api_main, "TurtleCreator", FakeTurtleCreator)
    monkeypatch.setattr(api_main, "ZIPPED_TTLS_PATH", str(archive_path))

    response = api_test_env.get("/export_turtles/?ontologies=test", auth=AUTH)

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="ttls.zip"'
    assert response.content.startswith(b"PK")
    assert requested_ontologies == [["test"]]


def test_import_neo4j(
    api_test_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_path = tmp_path / "ttls.zip"
    archive_path.write_bytes(b"archive")
    importer_arguments: dict[str, str | None] = {}
    import_completed = False

    class FakeNeo4jImporter:
        def __init__(
            self, neo4j_uri: str | None, neo4j_user: str | None, neo4j_pwd: str | None
        ) -> None:
            importer_arguments.update(
                uri=neo4j_uri, user=neo4j_user, password=neo4j_pwd
            )

        def import_neo4j(self) -> None:
            nonlocal import_completed
            import_completed = True

    monkeypatch.setattr(api_main, "Neo4jImporter", FakeNeo4jImporter)
    monkeypatch.setattr(api_main, "ZIPPED_TTLS_PATH", str(archive_path))

    response = api_test_env.get("/import_neo4j/", auth=AUTH)

    assert response.status_code == 200
    assert response.json() == {"status": "Neo4j import completed successfully."}
    assert import_completed
    assert importer_arguments == {
        "uri": api_main.NEO4J_URI,
        "user": api_main.NEO4J_USER,
        "password": api_main.NEO4J_PASSWORD,
    }


def test_delete_ontology(api_test_env: TestClient) -> None:
    response = api_test_env.delete(
        "/delete_ontology/?ontology_name=test",
        auth=AUTH,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "Ontology 'test' deleted successfully."}
    assert api_test_env.get("/ontologies/").json()["count"] == 0


def test_delete_all_ontologies(api_test_env: TestClient) -> None:
    response = api_test_env.delete("/delete_ontologies/", auth=AUTH)

    assert response.status_code == 200
    assert response.json() == {"status": "All ontologies deleted successfully."}
    assert api_test_env.get("/ontologies/").json()["count"] == 0
