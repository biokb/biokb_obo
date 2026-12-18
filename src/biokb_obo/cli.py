import os

import click
from dotenv import load_dotenv
from sqlalchemy import create_engine

from biokb_obo import __version__
from biokb_obo.api.main import run_api as run_server

# from biokb_obo.api.main import run_server
from biokb_obo.constants import NEO4J_USER, PROJECT_NAME
from biokb_obo.db.manager import DbManager
from biokb_obo.neo4j.neo4j_importer import Neo4jImporter
from biokb_obo.rdf.turtle import TurtleCreator
from biokb_obo.db.tools import get_engine


@click.group()
@click.version_option(__version__)
def main() -> None:
    """Import in RDBMS, create turtle files and import into Neo4J.

    Please follow the steps:\n
    1. Import data using `import-data` command.\n
    2. Create TTL files using `create-turtles` command.\n
    3. Import TTL files into Neo4j using `import-neo4j` command.\n
    """
    pass


@main.command("import-data")
@click.option(
    "-f",
    "--force-download",
    is_flag=True,
    type=bool,
    default=False,
    help="Force re-download of the source file [default: False]",
)
@click.option(
    "-d",
    "--delete-files",
    is_flag=True,
    type=bool,
    default=False,
    help="Delete downloaded source files after import [default: False]",
)
@click.option(
    "-c",
    "--connection-string",
    type=str,
    default=f"sqlite:///{PROJECT_NAME}.db",
    help=f"SQLAlchemy engine URL [default: sqlite:///{PROJECT_NAME}.db]",
)
@click.option(
    "-e",
    "--env",
    type=str,
    default=None,
    help="Environment file to load for configuration (default: None)",
)
def import_data(
    force_download: bool,
    connection_string: str | None,
    delete_files: bool = False,
    env: str | None = None,
) -> None:
    """Import data.

    Args:
        force_download (bool): Force re-download of the source file (default: False)
        connection_string (str): SQLAlchemy engine URL (default: sqlite:///obo.db)
        delete_files (bool): Delete downloaded source files after import (default: False)
    """
    engine = get_engine(
        connection_string=connection_string,
        path_to_env_file=env,
    )
    DbManager(engine=engine).import_data(
        force_download=force_download, delete_files=delete_files
    )


@main.command("create-turtles")
@click.option(
    "-c",
    "--connection-string",
    type=str,
    default=f"sqlite:///{PROJECT_NAME}.db",
    help=f"SQLAlchemy engine URL [default: sqlite:///{PROJECT_NAME}.db]",
)
def create_turtles(connection_string: str = f"sqlite:///{PROJECT_NAME}.db") -> None:
    """Create TTL files from local database.

    Args:
        connection_string (str): SQLAlchemy engine URL
    """
    path_to_zip = TurtleCreator(create_engine(connection_string)).create_turtles()
    click.echo(
        f"Path to the zip file containing all generated Turtle files. {path_to_zip}"
    )


@main.command("import-neo4j")
@click.option(
    "--uri",
    "-i",
    default="bolt://localhost:7687",
    help='Neo4j database URI [default:"bolt://localhost:7687"]',
)
@click.option(
    "--user", "-u", default=NEO4J_USER, help='Neo4j username [default="neo4j"]'
)
@click.option("--password", "-p", required=True, help="Neo4j password")
def import_neo4j(
    password: str, uri: str = "bolt://localhost:7687", user: str = NEO4J_USER
) -> None:
    """Import TTL files into Neo4j database."""
    Neo4jImporter(neo4j_uri=uri, neo4j_user=user, neo4j_pwd=password).import_neo4j()


@main.command("run-api")
@click.option(
    "--host", "-h", default="0.0.0.0", help="API server host [default: 0.0.0.0]"
)
@click.option("--port", "-P", default=8000, help="API server port [default: 8000]")
@click.option("--user", "-u", default="admin", help="API username [default=admin]")
@click.option("--password", "-p", default="admin", help="API password [default: admin]")
def run_api(
    host: str = "0.0.0.0",
    port: int = 8000,
    user: str = "admin",
    password: str = "admin",
) -> None:
    """Run the API server.

    Args:
        host (str): API server host
        port (int): API server port
        user (str): API username
        password (str): API password
    """
    # check if .env file exists
    if os.path.exists(".env"):
        load_dotenv(".env", override=True)

    # set env variables for API authentication
    os.environ["API_USER"] = user
    os.environ["API_PASSWORD"] = password
    host_shown = "127.0.0.1" if host == "0.0.0.0" else host
    click.echo(f"API server running at http://{host_shown}:{port}/docs#/")
    run_server(host=host, port=port)


if __name__ == "__main__":
    main()
