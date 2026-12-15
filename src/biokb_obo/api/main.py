import logging
import os
import secrets
from collections import defaultdict
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from enum import StrEnum
from typing import Annotated, Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import (
    Engine,
    NullPool,
    StaticPool,
    String,
    Text,
    create_engine,
    event,
    func,
    select,
    text,
)
from sqlalchemy.orm import Session, sessionmaker

from biokb_obo.api import schemas
from biokb_obo.api.tags import Tag
from biokb_obo.constants import (
    DB_DEFAULT_CONNECTION_STR,
    NEO4J_PASSWORD,
    NEO4J_URI,
    NEO4J_USER,
    ZIPPED_TTLS_PATH,
)
from biokb_obo.db import manager, models
from biokb_obo.rdf.neo4j_importer import Neo4jImporter
from biokb_obo.rdf.turtle import TurtleCreator

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

security = HTTPBasic()
ADMIN_USERNAME = os.environ.get("OBO_API_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("OBO_API_PASSWORD", "admin")


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA journal_mode = WAL")
            cursor.execute("PRAGMA busy_timeout = 5000")
        finally:
            cursor.close()


def get_engine() -> Engine:
    db_url = os.getenv("CONNECTION_STR", DB_DEFAULT_CONNECTION_STR)
    if db_url.startswith("sqlite"):
        is_memory = ":memory:" in db_url
        sqlite_kwargs: dict[str, Any] = {
            "connect_args": {"check_same_thread": False},
        }
        if is_memory:
            sqlite_kwargs["poolclass"] = StaticPool
        else:
            sqlite_kwargs["poolclass"] = NullPool

        engine = create_engine(db_url, **sqlite_kwargs)
        event.listen(engine, "connect", _set_sqlite_pragmas)
        return engine

    engine: Engine = create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=int(os.environ.get("DB_POOL_RECYCLE", "1800")),
        pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
        max_overflow=int(os.environ.get("DB_POOL_MAX_OVERFLOW", "20")),
        pool_timeout=int(os.environ.get("DB_POOL_TIMEOUT", "10")),
    )
    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            connection.execute(text("PRAGMA foreign_keys=ON"))

    return engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage the lifespan of the FastAPI application, including database engine setup and teardown."""
    engine: Engine = get_engine()
    logger.info(f"Setting up database engine {engine}")
    models.Base.metadata.create_all(engine)
    app.state.engine = engine
    app.state.session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield
    finally:
        engine.dispose()


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


DBSession = Annotated[Session, Depends(get_session)]


def search_model(
    db: Session,
    model: type[models.Base],
    params: schemas.PaginationParams,
) -> dict[str, int | list[models.Base]]:
    filters = []
    values = params.model_dump(exclude={"limit", "offset"}, exclude_none=True)
    for field_name, value in values.items():
        column = model.__table__.columns.get(field_name)
        if column is None:
            continue
        if isinstance(column.type, (String, Text)):
            filters.append(column.like(value))
        else:
            filters.append(column == value)

    count_statement = select(func.count()).select_from(model).where(*filters)
    statement = select(model).where(*filters).limit(params.limit).offset(params.offset)
    try:
        total_count = db.execute(count_statement).scalar_one()
        results = list(db.execute(statement).scalars().all())
        return {
            "count": total_count,
            "limit": params.limit,
            "offset": params.offset,
            "results": results,
        }
    except Exception as e:
        logger.error(f"Error searching {model.__tablename__}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error searching {model.__tablename__}: {e}",
        ) from e


description = """Open biological ontology (OBO) data API.

This is the BioKB implementation for accessing OBO data. Data are locally stored and managed within the BioKB infrastructure.

If you use this API, please cite the BioKB implementation accordingly and provide appropriate credit to the OBO resources.

References:
- OBO Website: https://www.obofoundry.org/
"""

app = FastAPI(
    title="Open biological ontology (OBO) data API",
    description=description,
    version="0.1.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)


def run_api(host: str = "0.0.0.0", port: int = 8000) -> None:
    uvicorn.run(
        app="biokb_obo.api.main:app",
        host=host,
        port=port,
        log_level="warning",
    )


def verify_credentials(
    credentials: Annotated[HTTPBasicCredentials, Depends(security)],
) -> str:
    if not ADMIN_USERNAME or not ADMIN_PASSWORD:
        logger.error("Import credentials are not configured")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication is not configured",
        )

    is_correct_username = secrets.compare_digest(
        credentials.username.encode("utf-8"),
        ADMIN_USERNAME.encode("utf-8"),
    )
    is_correct_password = secrets.compare_digest(
        credentials.password.encode("utf-8"),
        ADMIN_PASSWORD.encode("utf-8"),
    )
    if not (is_correct_username and is_correct_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


###############################################################################
# Database Management
###############################################################################
@app.post(
    path="/import_data/",
    response_model=manager.ImportStatistics,
    tags=[Tag.DB_MANAGE],
    summary="Download and import OBO data into the database",
)
async def import_data(
    _username: Annotated[str, Depends(verify_credentials)],
    ontologies: str = Query(
        default="bto, doid",
        description=(
            "Provide a list of OBO ontology names separated by commas. "
            "Please check the available ontologies on the OBO Foundry website https://obofoundry.org/. "
            "Use the ID like go for Gene Ontology."
        ),
    ),
    force_download: bool = Query(
        False,
        description=(
            "Whether to re-download data files even if they already exist,"
            " ensuring the newest version."
        ),
    ),
    rebuild: bool = Query(
        False,
        description=("Whether to rebuild the whole database from scratch."),
    ),
    overwrite: bool = Query(
        False,
        description=("Overwrites ontologies if already exists in the database."),
    ),
    delete_files: bool = Query(
        False,
        description=(
            "Whether to delete the downloaded files"
            " after importing them into the database."
        ),
    ),
) -> manager.ImportStatistics:
    """Download data (if not exists) and load in database.

    This endpoint allows you to import OBO ontology data into the database.
    You can specify which ontologies to import, whether to force download,
    rebuild the database, and overwrite existing data.
    """
    try:
        dbm = manager.DbManager()
        obo_names = [name.strip() for name in ontologies.split(",")]
        result: manager.ImportStatistics = dbm.import_data(
            obo_names=obo_names,
            force_download=force_download,
            rebuild=rebuild,
            overwrite=overwrite,
            delete_files=delete_files,
        )
    except Exception as e:
        logger.error(f"Error importing data: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error importing data. {e}",
        ) from e
    return result


@app.get("/export_turtles/", tags=[Tag.DB_MANAGE], summary="Export RDF(turtle) files")
async def export_turtles(
    _username: Annotated[str, Depends(verify_credentials)],
    ontologies: str = Query(
        default="bto, doid",
        description=(
            "Provide a list of OBO ontology names separated by commas. "
            "Please check the available ontologies on the OBO Foundry website."
        ),
    ),
) -> FileResponse:
    try:
        obo_names = [name.strip() for name in ontologies.split(",")]
        # check if obo_names exists in database
        dbm = manager.DbManager()
        for name in obo_names:
            if not dbm._ontology_exists(name):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Ontology '{name}' not found in the database.",
                )
        TurtleCreator().create_turtles(obo_names=obo_names)
    except Exception as e:
        logger.error(f"Error generating TTL files: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating TTL files. Data already imported? {e}",
        ) from e
    return FileResponse(
        path=ZIPPED_TTLS_PATH, filename="ttls.zip", media_type="application/zip"
    )


@app.get("/import_neo4j/", tags=[Tag.DB_MANAGE])
async def import_neo4j(
    _username: Annotated[str, Depends(verify_credentials)],
    uri: str | None = Query(
        default=os.environ.get("NEO4J_URI") or NEO4J_URI,
        description="The Neo4j URI. If not provided, "
        "the default from environment variable is used.",
    ),
    user: str | None = Query(
        default=os.environ.get("NEO4J_USER") or NEO4J_USER,
        description="The Neo4j user. If not provided,"
        " the default from environment variable is used.",
    ),
    password: str | None = Query(
        default=NEO4J_PASSWORD,
        description="The Neo4j password. If not provided,"
        " the default from environment variable is used.",
    ),
) -> dict[str, str]:
    """Import RDF turtle files in Neo4j."""
    try:
        if not os.path.exists(ZIPPED_TTLS_PATH):
            raise HTTPException(
                status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
                detail=(
                    "Zipped TTL files not found. Please "
                    "generate them first using /export_turtles/ endpoint."
                ),
            )
        importer = Neo4jImporter(neo4j_uri=uri, neo4j_user=user, neo4j_pwd=password)
        importer.import_neo4j()
    except Exception as e:
        logger.error(f"Error importing data into Neo4j: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error importing data into Neo4j: {e}",
        ) from e
    return {"status": "Neo4j import completed successfully."}


@app.delete(
    "/delete_ontology/",
    tags=[Tag.DB_MANAGE],
    summary="Delete an ontology by internal ID or ontology name.",
)
async def delete_ontology(
    _username: Annotated[str, Depends(verify_credentials)],
    db: DBSession,
    internal_id: int | None = Query(
        None, description="Internal ID of the ontology to delete"
    ),
    ontology_name: str | None = Query(
        None, description="Ontology ID as you found on https://obofoundry.org/ e.g. go"
    ),
) -> dict[str, str]:
    """Delete an ontology by internal ID or ontology ID. Check /ontologies/ for available IDs."""
    if internal_id is None and ontology_name is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either internal_id or ontology_name must be provided.",
        )

    try:
        ontology = None
        if internal_id is not None:
            ontology = db.get(models.Ontology, internal_id)
        elif ontology_name is not None:
            ontology = (
                db.query(models.Ontology)
                .filter(models.Ontology.name == ontology_name)
                .first()
            )

        if not ontology:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ontology not found.",
            )
        db.delete(ontology)
        db.commit()
    except Exception as e:
        logger.error(f"Error deleting ontology: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting ontology: {e}",
        ) from e
    return {"status": f"Ontology '{ontology.name}' deleted successfully."}


@app.delete(
    "/delete_ontologies/", tags=[Tag.DB_MANAGE], summary="Delete all ontologies"
)
async def delete_all_ontologies(
    _username: Annotated[str, Depends(verify_credentials)],
    db: DBSession,
) -> dict[str, str]:
    """Delete all ontologies."""
    try:
        engine = get_engine()
        models.Base.metadata.drop_all(bind=engine)
        models.Base.metadata.create_all(bind=engine)
    except Exception as e:
        logger.error(f"Error deleting all ontologies: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting all ontologies: {e}",
        ) from e
    return {"status": "All ontologies deleted successfully."}


########################################################################
# OBO API endpoints
########################################################################


@app.get(
    "/ontologies/",
    response_model=schemas.SearchResponse[schemas.OntologySchema],
    tags=[Tag.OBO],
)
async def get_ontologies(
    db: DBSession,
    filters: Annotated[schemas.OntologySearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve ontologies."""
    return search_model(db, models.Ontology, filters)


class SynonymType(StrEnum):
    EXACT = "exact"
    BROAD = "broad"
    NARROW = "narrow"
    RELATED = "related"


@app.get(
    "/terms_by_synonym/",
    response_model=list[schemas.OntologySynonymSchema],
    tags=[Tag.OBO],
)
async def get_terms_by_synonym(
    db: DBSession,
    synonym: Annotated[str, Query(min_length=2)],
    ontology_ids: Annotated[list[int] | None, Query()] = None,
    synonym_type: Annotated[SynonymType | None, Query()] = None,
) -> list[schemas.OntologySynonymSchema]:
    """Search terms by synonym."""
    stmt = (
        select(
            models.Synonym.synonym,
            models.Synonym.type,
            models.Term.name,
            models.Term.id,
            models.Ontology.name,
            models.Ontology.id,
        )
        .select_from(models.Ontology)
        .join(models.Term)
        .join(models.Synonym)
        .where(models.Synonym.synonym.ilike(synonym))
    )
    if synonym_type:
        stmt = stmt.where(models.Synonym.type == synonym_type.value)
    if ontology_ids:
        stmt = stmt.where(models.Ontology.id.in_(ontology_ids))
    logger.info(f"Executing statement: {stmt}")
    results = db.execute(stmt).all()
    return_values = defaultdict(list)

    for s_name, s_type, t_name, t_id, o_name, o_id in results:
        return_values[s_name].append((s_type, t_name, t_id, o_name, o_id))
    return [
        schemas.OntologySynonymSchema(
            synonym_name=synonym_name,
            ontologies=[
                schemas.TermOntologySchema(
                    term_name=t_name,
                    term_id=t_id,
                    term_type=t_type,
                    ontology_name=o_name,
                    ontology_id=o_id,
                )
                for t_type, t_name, t_id, o_name, o_id in values
            ],
        )
        for synonym_name, values in return_values.items()
    ]


@app.get(
    "/ontologies/statistics/",
    response_model=list[schemas.OntologyStatisticsSchema],
    tags=[Tag.OBO],
)
async def get_ontologies_statistics(
    db: DBSession,
) -> list[schemas.OntologyStatisticsSchema]:
    """Search and retrieve ontologies."""
    # get statistics for ontologies
    stmt = select(models.Ontology.id, models.Ontology.name).select_from(models.Ontology)
    ontologies = db.execute(stmt).all()
    results: list[schemas.OntologyStatisticsSchema] = []
    for ontology_id, ontology_name in ontologies:
        stmt_count_terms = (
            select(func.count(models.Term.id))
            .select_from(models.Ontology)
            .join(models.Term)
            .where(models.Ontology.id == ontology_id)
            .group_by(models.Ontology.id)
        )
        term_count = db.execute(stmt_count_terms).scalar()
        stmt_count_synonyms = (
            select(func.count(models.Synonym.id))
            .select_from(models.Ontology)
            .join(models.Term)
            .join(models.Synonym)
            .where(models.Ontology.id == ontology_id)
            .group_by(models.Ontology.id)
        )
        synonym_count = db.execute(stmt_count_synonyms).scalar()
        stmt_count_xrefs = (
            select(func.count(models.XRef.id))
            .select_from(models.Ontology)
            .join(models.Term)
            .join(models.XRef)
            .where(models.Ontology.id == ontology_id)
            .group_by(models.Ontology.id)
        )
        xref_count = db.execute(stmt_count_xrefs).scalar()

        results.append(
            schemas.OntologyStatisticsSchema(
                ontology_id=ontology_id,
                ontology_name=ontology_name,
                term_count=term_count or 0,
                synonym_count=synonym_count or 0,
                xref_count=xref_count or 0,
            )
        )
    return results


@app.get(
    "/ontology/names/suggest",
    response_model=list[str],
    tags=[Tag.OBO],
)
async def suggest_ontology_name(
    db: DBSession,
    name: Annotated[str, Query()],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    order: Annotated[SortOrder, Query(description="Sort direction")] = SortOrder.ASC,
) -> list[str]:
    """Suggest ontologies starts with the given name."""
    stmt_query = (
        select(models.Ontology)
        .where(models.Ontology.name.ilike(f"{name}%"))
        .offset(offset)
        .limit(limit)
        .order_by(
            models.Ontology.name.asc()
            if order == SortOrder.ASC
            else models.Ontology.name.desc()
        )
    )
    return [ontology.name for ontology in db.execute(stmt_query).scalars().all()]


@app.get(
    "/terms/",
    response_model=schemas.SearchResponse[schemas.TermSchema],
    tags=[Tag.OBO],
)
async def search_terms(
    db: DBSession,
    filters: Annotated[schemas.TermSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve terms."""
    return search_model(db, models.Term, filters)


@app.get(
    "/term/names/suggest",
    response_model=list[str],
    tags=[Tag.OBO],
)
async def suggest_term_name(
    db: DBSession,
    name: Annotated[str, Query()],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    order: Annotated[SortOrder, Query(description="Sort direction")] = SortOrder.ASC,
) -> list[str]:
    """Suggest terms starts with the given name."""
    stmt_query = (
        select(models.Term)
        .where(models.Term.name.ilike(f"{name}%"))
        .offset(offset)
        .limit(limit)
        .order_by(
            models.Term.name.asc()
            if order == SortOrder.ASC
            else models.Term.name.desc()
        )
    )
    return [term.name for term in db.execute(stmt_query).scalars().all()]


@app.get(
    "/parent_children/",
    response_model=schemas.SearchResponse[schemas.ParentChildSchema],
    tags=[Tag.OBO],
)
async def search_parent_children(
    db: DBSession,
    filters: Annotated[schemas.ParentChildSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve parent-child links."""
    return search_model(db, models.ParentChild, filters)


@app.get(
    "/relation_types/",
    response_model=schemas.SearchResponse[schemas.RelationTypeSchema],
    tags=[Tag.OBO],
)
async def search_relation_types(
    db: DBSession,
    filters: Annotated[schemas.RelationTypeSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve relation types."""
    return search_model(db, models.RelationType, filters)


@app.get(
    "/relations/",
    response_model=schemas.SearchResponse[schemas.RelationSchema],
    tags=[Tag.OBO],
)
async def search_relations(
    db: DBSession,
    filters: Annotated[schemas.RelationSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve relations."""
    return search_model(db, models.Relation, filters)


@app.get(
    "/synonyms/",
    response_model=schemas.SearchResponse[schemas.SynonymSchema],
    tags=[Tag.OBO],
)
async def search_synonyms(
    db: DBSession,
    filters: Annotated[schemas.SynonymSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve synonyms."""
    return search_model(db, models.Synonym, filters)


@app.get(
    "/identifiers/",
    response_model=schemas.SearchResponse[schemas.IdentifierSchema],
    tags=[Tag.OBO],
)
async def search_identifiers(
    db: DBSession,
    filters: Annotated[schemas.IdentifierSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve identifiers."""
    return search_model(db, models.Identifier, filters)


@app.get(
    "/xrefs/",
    response_model=schemas.SearchResponse[schemas.XRefSchema],
    tags=[Tag.OBO],
)
async def search_xrefs(
    db: DBSession,
    filters: Annotated[schemas.XRefSearch, Query()],
) -> dict[str, int | list[models.Base]]:
    """Search and retrieve cross-references."""
    return search_model(db, models.XRef, filters)


@app.get(
    "/xrefs_databases/",
    response_model=list[schemas.XRefsDatabasesSchema],
    tags=[Tag.OBO],
)
async def get_xrefs_databases(
    db: DBSession,
    obo_names: Annotated[list[str] | None, Query()] = None,
) -> list[schemas.XRefsDatabasesSchema]:
    """Search and retrieve cross-reference databases and counts."""
    stmt = (
        select(
            models.Ontology.name, models.XRef.database, func.count(models.XRef.database)
        )
        .select_from(models.XRef)
        .join(models.Term)
        .join(models.Ontology)
        .group_by(models.Ontology.name, models.XRef.database)
        .order_by(models.Ontology.name, models.XRef.database)
    )
    if obo_names:
        for obo_name in obo_names:
            stmt = stmt.where(models.Ontology.name.ilike(obo_name))
    return [
        schemas.XRefsDatabasesSchema(
            ontology_name=row[0], xref_database=row[1], count=row[2]
        )
        for row in db.execute(stmt).fetchall()
    ]
