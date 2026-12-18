"""Test Turtle RDF exports generated from the local test ontology."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from zipfile import ZipFile

import pytest
from rdflib import RDF, Graph, Literal, URIRef
from sqlalchemy import Engine, create_engine

from biokb_obo.db import manager
from biokb_obo.rdf import namespaces
from biokb_obo.rdf.turtle import (
    TurtleCreator,
    create_turtles,
    get_resource_label,
)

FILE_NAME = "test.owl"
TEST_OWL_FILEPATH = Path(__file__).resolve().parent / "data" / FILE_NAME
XSD_STRING = URIRef("http://www.w3.org/2001/XMLSchema#string")


@pytest.fixture(scope="module")
def test_engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """Import the test ontology into an isolated SQLite database."""
    data_folder = tmp_path_factory.mktemp("rdf-data")
    shutil.copyfile(TEST_OWL_FILEPATH, data_folder / FILE_NAME)
    engine = create_engine(f"sqlite:///{data_folder / 'test.sqlite'}")

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(manager, "DATA_FOLDER", data_folder)
        manager.DbManager(engine).import_data(["test"], rebuild=True)
        yield engine

    engine.dispose()


def _read_archive(archive_path: str) -> dict[str, Graph]:
    """Parse every Turtle file in an export archive."""
    with ZipFile(archive_path) as archive:
        return {
            name: Graph().parse(data=archive.read(name), format="turtle")
            for name in archive.namelist()
        }


def test_rdf_name_helpers() -> None:
    assert get_resource_label("http://purl.obolibrary.org/obo/CHEBI_15377") == "DbChebi"
    assert (
        TurtleCreator._format_relation_name("some complex relation-name")
        == "SOME_COMPLEX_RELATION_NAME"
    )


def test_create_turtles_archive(test_engine: Engine, tmp_path: Path) -> None:
    """Test the creation of Turtle RDF export archive."""
    export_path = tmp_path / "export"
    creator = TurtleCreator(test_engine)
    creator._set_ttls_folder(str(export_path))

    result = creator.create_turtles(["test"])
    graphs = _read_archive(result)

    assert Path(result) == export_path.with_suffix(".zip")
    assert not export_path.exists()
    assert {name: len(graph) for name, graph in graphs.items()} == {
        "obo_term.ttl": 57,
        "obo_parent_child.ttl": 9,
        "obo_relation.ttl": 5,
        "obo_xref.ttl": 1,
    }


def test_term_turtle_content(test_engine: Engine, tmp_path: Path) -> None:
    """Test the content of the term Turtle file."""
    export_path = tmp_path / "terms"
    creator = TurtleCreator(test_engine)
    creator._set_ttls_folder(str(export_path))
    graphs = _read_archive(creator.create_turtles(["test"]))

    cell = URIRef("http://purl.obolibrary.org/obo/CL_0000000")
    graph = graphs["obo_term.ttl"]
    assert (cell, RDF.type, namespaces.NODE_NS["Term"]) in graph
    assert (cell, RDF.type, namespaces.NODE_NS["OBO"]) in graph
    assert (cell, RDF.type, namespaces.NODE_NS["DbCl"]) in graph
    assert (
        cell,
        namespaces.REL_NS["name"],
        Literal("cell", datatype=XSD_STRING),
    ) in graph
    assert (
        cell,
        namespaces.REL_NS["definition"],
        Literal(
            "A material entity of anatomical origin (part of or deriving from an "
            "organism) that has as its parts a maximally connected cell compartment "
            "surrounded by a plasma membrane.",
            datatype=XSD_STRING,
        ),
    ) in graph


def test_relationship_turtle_content(test_engine: Engine, tmp_path: Path) -> None:
    """Test the content of the relationship Turtle file."""
    export_path = tmp_path / "relationships"
    creator = TurtleCreator(test_engine)
    creator._set_ttls_folder(str(export_path))
    graphs = _read_archive(creator.create_turtles(["test"]))

    cell = URIRef("http://purl.obolibrary.org/obo/CL_0000000")
    anatomical_entity = URIRef("http://purl.obolibrary.org/obo/OBOTEST_0000001")
    restricted_cell = URIRef("http://purl.obolibrary.org/obo/OBOTEST_0000011")

    assert (
        cell,
        namespaces.REL_NS["IS_A"],
        anatomical_entity,
    ) in graphs["obo_parent_child.ttl"]
    assert (
        restricted_cell,
        namespaces.REL_NS["LOCATED_IN"],
        anatomical_entity,
    ) in graphs["obo_relation.ttl"]


def test_xref_turtle_content(test_engine: Engine, tmp_path: Path) -> None:
    """Test the content of the xref Turtle file."""
    export_path = tmp_path / "xrefs"
    creator = TurtleCreator(test_engine)
    creator._set_ttls_folder(str(export_path))
    graphs = _read_archive(creator.create_turtles(["test"]))

    assert (
        URIRef("http://purl.obolibrary.org/obo/CL_0000000"),
        namespaces.REL_NS["HAS_XREF"],
        URIRef("http://purl.bioontology.org/ontology/MESH/D002477"),
    ) in graphs["obo_xref.ttl"]


def test_create_turtles_helper(test_engine: Engine, tmp_path: Path) -> None:
    """Test the helper function for creating Turtle RDF export archive."""
    archive_path = create_turtles(
        ["test"],
        engine=test_engine,
        export_to_folder=str(tmp_path / "helper-export"),
    )

    assert Path(archive_path).is_file()
