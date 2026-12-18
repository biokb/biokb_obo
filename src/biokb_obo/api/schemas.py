from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

ResultT = TypeVar("ResultT")


class PaginationParams(BaseModel):
    limit: Annotated[int, Field(ge=1, le=1000)] = 100
    offset: Annotated[int, Field(ge=0)] = 0


class SearchResponse(BaseModel, Generic[ResultT]):
    count: int
    limit: int
    offset: int
    results: list[ResultT]


class OntologySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    title: str | None
    iri: str | None
    version: str | None
    date: str | None
    description: str | None
    license: str | None


class OntologySynonymSchema(BaseModel):
    synonym_name: str
    ontologies: list["TermOntologySchema"]


class TermOntologySchema(BaseModel):
    term_name: str
    term_id: int
    term_type: str
    ontology_name: str
    ontology_id: int


class OntologyNameSchema(BaseModel):
    id: int
    name: str


class OntologySearch(PaginationParams):
    id: int | None = None
    name: str | None = None
    title: str | None = None
    iri: str | None = None
    version: str | None = None
    date: str | None = None
    description: str | None = None
    license: str | None = None


class OntologyStatisticsSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ontology_id: int
    ontology_name: str
    term_count: int
    synonym_count: int
    xref_count: int


class TermSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    iri: str
    name: str
    definition: str | None
    ontology: OntologyNameSchema


class TermSearch(PaginationParams):
    id: int | None = None
    iri: str | None = None
    name: str | None = None
    definition: str | None = None
    ontology_id: int | None = None


class ParentChildSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int
    child_id: int


class ParentChildSearch(PaginationParams):
    id: int | None = None
    parent_id: int | None = None
    child_id: int | None = None


class RelationTypeSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    iri: str
    name: str


class RelationTypeSearch(PaginationParams):
    id: int | None = None
    iri: str | None = None
    name: str | None = None


class RelationSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    object_id: int
    relation_type_id: int


class RelationSearch(PaginationParams):
    id: int | None = None
    subject_id: int | None = None
    object_id: int | None = None
    relation_type_id: int | None = None


class SynonymSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term_id: int
    synonym: str
    type: str | None


class SynonymSearch(PaginationParams):
    id: int | None = None
    term_id: int | None = None
    synonym: str | None = None
    type: str | None = None


class IdentifierSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term_id: int
    identifier: str


class IdentifierSearch(PaginationParams):
    id: int | None = None
    term_id: int | None = None
    identifier: str | None = None


class XRefSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term_id: int
    database: str
    reference_id: str
    uri: str | None


class XRefSearch(PaginationParams):
    id: int | None = None
    term_id: int | None = None
    database: str | None = None
    reference_id: str | None = None
    uri: str | None = None


class XRefsDatabasesSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ontology_name: str
    xref_database: str
    count: int


# Schema for Pytests


class TermSchemaForPytest(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    iri: str
    name: str
    definition: str | None
    ontology_id: int
    ontology: OntologySchema
    synonyms: list[SynonymSchema]
    identifiers: list[IdentifierSchema]
    xrefs: list[XRefSchema]
    children_relationships: list[ParentChildSchema]
    outgoing_relations: list[RelationSchema]
    incoming_relations: list[RelationSchema]
