import logging
import os
from calendar import c
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import NullPool, StaticPool, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import ArgumentError, OperationalError

from biokb_obo.constants import DB_DEFAULT_CONNECTION_STR

logger = logging.getLogger(__name__)

CONNECTION_STR_FOR_PYTEST: str | None = (
    None  # Used for testing purposes to override the connection string
)


def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA journal_mode = WAL")
            cursor.execute("PRAGMA busy_timeout = 5000")
        finally:
            cursor.close()


def get_engine(
    connection_string: str | None = None, path_to_env_file: str | None = None
) -> Engine:
    """Get a SQLAlchemy engine based on the provided connection string or environment file.

    The function prioritizes environment variables in the following order:
        1. connection_string option specifying the connection string directly
        2. path_to_env_file option specifying the path to the environment file with CONNECTION_STR variable
        3. if file exists .env file with CONNECTION_STR variable
        4. Default connection string (sqlite:///~/.biokb/biokb.db)
    Args:
        connection_string (Optional[str]): SQLAlchemy engine URL (default: None)
        path_to_env_file (Optional[str]): Environment file to load for configuration (default: None)
    Returns:
        Engine: SQLAlchemy engine if connection string is valid, otherwise default engine
    """
    connection_fetch_method = None
    if CONNECTION_STR_FOR_PYTEST:
        connection_string = CONNECTION_STR_FOR_PYTEST
        connection_fetch_method = "test connection string"

    if connection_string:
        connection_fetch_method = "direct connection string"

    elif path_to_env_file:
        connection_fetch_method = f"environment file {path_to_env_file}"
        # check if the provided env file exists
        if not os.path.exists(path_to_env_file):
            raise ValueError(
                f"Provided environment file {path_to_env_file} does not exist. Please provide a valid environment "
                "file or specify the connection string directly with the -c argument."
            )
        logger.info(f"Loading CONNECTION_STR variables from {path_to_env_file} file.")
        load_dotenv(path_to_env_file, override=True)
        connection_string = os.getenv("CONNECTION_STR")
        if connection_string is None:
            raise ValueError(
                f"CONNECTION_STR environment variable not found in {path_to_env_file} file. Please provide a valid environment "
                "file with CONNECTION_STR or specify the connection string directly with the -c argument."
            )
    elif os.path.exists(".env"):
        connection_fetch_method = "environment file .env"
        logger.info("Loading CONNECTION_STR variables from .env file.")
        load_dotenv(".env", override=True)
        connection_string = os.getenv("CONNECTION_STR")
        if connection_string is None:
            raise ValueError(
                "CONNECTION_STR environment variable not found in .env file. "
                "Please provide a valid .env file or specify the connection string directly with the -c argument."
            )
    # if all previous attempts to create an engine failed, use the default connection string
    elif connection_string is None:
        connection_fetch_method = (
            f"default connection string {DB_DEFAULT_CONNECTION_STR}"
        )
        logger.info(
            f"Loading CONNECTION_STR variables from default connection string {DB_DEFAULT_CONNECTION_STR}."
        )
        connection_string = DB_DEFAULT_CONNECTION_STR

    try:
        if connection_string.startswith("sqlite"):
            is_memory = ":memory:" in connection_string
            sqlite_kwargs: dict[str, Any] = {
                "connect_args": {"check_same_thread": False},
            }
            if is_memory:
                sqlite_kwargs["poolclass"] = StaticPool
            else:
                sqlite_kwargs["poolclass"] = NullPool

            engine = create_engine(connection_string, **sqlite_kwargs)
            event.listen(engine, "connect", _set_sqlite_pragmas)
        else:
            try:
                engine: Engine = create_engine(
                    connection_string,
                    pool_pre_ping=True,
                    pool_recycle=int(os.environ.get("DB_POOL_RECYCLE", "1800")),
                    pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
                    max_overflow=int(os.environ.get("DB_POOL_MAX_OVERFLOW", "20")),
                    pool_timeout=int(os.environ.get("DB_POOL_TIMEOUT", "10")),
                )
            except ArgumentError as e:
                raise ValueError(
                    f"Failed to create engine with connection string {connection_string} "
                    f"(fetched using {connection_fetch_method}). "
                    f"Original error: \n\t{type(e).__name__}: {e}"
                )
        with engine.connect() as con:
            con.execute(text("SELECT 1"))
            logger.info(
                f"Successfully connected to the database using {connection_fetch_method}."
            )
    except OperationalError as e:
        raise ValueError(
            f"Failed to create engine with provided connection string {connection_string}"
            f" (fetched using {connection_fetch_method}). "
            "Please check the connection string and method used, then try again. "
            f"Original error: {e}"
        )

    return engine
