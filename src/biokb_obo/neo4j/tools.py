import logging
import os

from dotenv import load_dotenv
from neo4j import Driver, GraphDatabase

from biokb_obo.constants import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger: logging.Logger = logging.getLogger(name=__name__)
logger.addHandler(logging.NullHandler())


def get_driver(
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
    env_file_path: str | None = None,
) -> Driver:
    env_vars = ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD")
    if uri and user and password:
        nj_uri, nj_user, nj_pw = uri, user, password
    elif env_file_path:
        if os.path.exists(env_file_path):
            logger.info(f"Loading environment variables from {env_file_path}")
            load_dotenv(env_file_path, override=True)
            nj_uri, nj_user, nj_pw = (os.environ.get(var) for var in env_vars)
            if not all([nj_uri, nj_user, nj_pw]):
                raise OSError(
                    f"One or more Neo4j environment variables {env_vars} not set after loading {env_file_path}",
                )
        else:
            raise FileNotFoundError(
                f"Environment file for Neo4j settings was not found: {env_file_path}"
            )
    elif os.path.exists(".env"):
        logger.info("Loading environment variables from .env")
        load_dotenv(".env", override=True)
        nj_uri, nj_user, nj_pw = (os.environ.get(var) for var in env_vars)
        if not all([nj_uri, nj_user, nj_pw]):
            raise OSError(
                f"One or more Neo4j environment variables {env_vars} not set after loading .env"
            )
    else:
        # try to get Neo4j settings from environment variables directly
        nj_uri, nj_user, nj_pw = (os.environ.get(var) for var in env_vars)
        if not all([nj_uri, nj_user, nj_pw]) and any([nj_uri, nj_user, nj_pw]):
            raise OSError(
                f"Not all required environment variables {env_vars} are set in environment"
            )
        else:
            nj_uri, nj_user, nj_pw = NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD

    if not nj_uri or not nj_user or not nj_pw:
        raise OSError("Neo4j settings are not properly configured")

    return GraphDatabase.driver(nj_uri, auth=(nj_user, nj_pw))
