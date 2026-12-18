# biokb-obo

Python tools for importing [OBO Foundry](https://obofoundry.org/) ontologies
into a relational database, querying their contents, and exporting an RDF
knowledge graph to Neo4j. The project is alpha software.

The importer downloads OWL files and stores ontology metadata, terms,
synonyms, identifiers, cross-references, hierarchies, and selected
Relation Ontology relationships. You can use it as a Python library, through
its command-line interface, or through a FastAPI service. SQLite and MySQL are
supported; Neo4j is optional.

## Requirements and installation

- Python 3.11 or newer.
- Internet access to download the requested ontologies and Relation Ontology.
- Optional: MySQL and Neo4j, either existing servers or the included Compose
  services.

Install from a checkout in a virtual environment:

```sh
git clone https://github.com/biokb/biokb_obo.git
cd biokb_obo
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

Alternatively, install the checkout with `uv sync`. The examples below assume
the virtual environment is activated. Downloads and imports can take time and
substantial disk space, depending on the ontologies.

## Python quick start

Import an ontology into a local SQLite database, then export its graph:

```python
from biokb_obo import create_turtles, get_engine, import_data

engine = get_engine("sqlite:///obo.db")
try:
    stats = import_data(["doid"], engine=engine)
    print(stats.model_dump())

    archive = create_turtles(obo_names=["doid"], engine=engine)
    print(archive)
finally:
    engine.dispose()
```

Use OBO IDs such as `doid`, `bto`, or `go` as ontology names. Existing
ontologies are skipped by default; `overwrite=True` replaces a previously
imported ontology and `force_download=True` refreshes its OWL file. The
returned statistics include imported and skipped ontologies. Downloads are
cached in `~/.biokb/obo/data/`; `delete_files=True` removes downloaded ontology
files after import.

The default export is `~/.biokb/obo/data/ttls.zip`. The export includes
term nodes, hierarchies, relationships, and selected cross-references. The
temporary Turtle directory is removed after it is archived. To select another
export location, pass `export_to_folder` to `create_turtles`; that directory
is used as temporary working space and **deleted** after the ZIP is created.
Use a dedicated directory with no files you need to keep.

For MySQL, pass a SQLAlchemy URL instead, for example
`mysql+pymysql://USER:PASSWORD@localhost:3306/biokb`. URL-encode special
characters in credentials. You can also use `DbManager(engine)` directly;
`DbManager.import_data(..., rebuild=True)` drops and recreates the library's
tables, so use it only when you intend to discard their contents.

### Import into Neo4j

After creating the default Turtle archive and starting Neo4j:

```python
import os

from biokb_obo import import_neo4j

import_neo4j(
    neo4j_uri="bolt://localhost:7687",
    neo4j_user="neo4j",
    neo4j_pwd=os.environ["NEO4J_PASSWORD"],
    delete_existing_graph=False,
)
```

The helper defaults to `delete_existing_graph=True`, which deletes matching
existing OBO nodes and orphaned `Resource` nodes before importing. Set it
explicitly as above to avoid that cleanup. `Neo4jImporter.import_ttl()` accepts
a `.ttl` file, a list of files, a directory, or a ZIP, but always performs
that cleanup first. Back up shared databases before importing.

## Command line

```sh
biokb_obo --help
biokb_obo create-turtles --connection-string sqlite:///obo.db
biokb_obo import-neo4j --uri bolt://localhost:7687 --user neo4j --password YOUR_PASSWORD
biokb_obo run-api --host 127.0.0.1 --port 8000
```

Each command also supports `--help`. `create-turtles` exports all imported
ontologies; `import-neo4j` reads the default ZIP and does not request graph
deletion. Passing passwords on a command line can expose them in shell history
or process listings; prefer the Python interface or API configuration where
appropriate.

**Current CLI limitations:** `import-data` does not accept ontology names and
currently imports no ontologies. Use the Python or HTTP API to populate the
database instead. Its default `--connection-string` also takes precedence over
`--env`, so pass `--connection-string` explicitly. Both `import-data` and
`create-turtles` default to `sqlite:///obo.db` in the current directory,
which differs from the library's default SQLite path.

## HTTP API

For a local API using the SQLite database from the quick start, create a
`.env` file in the working directory containing:

```dotenv
CONNECTION_STR=sqlite:///obo.db
```

Set the management credentials **before starting** the server:

```sh
export OBO_API_USERNAME=your_admin_username
export OBO_API_PASSWORD=your_strong_password
biokb_obo run-api --host 127.0.0.1 --port 8000
```

Open [the interactive API documentation](http://127.0.0.1:8000/docs) for
available parameters and responses. For example:

```sh
curl http://127.0.0.1:8000/
curl 'http://127.0.0.1:8000/ontologies/'
curl 'http://127.0.0.1:8000/terms/?name=cell'
curl --user "$OBO_API_USERNAME" -X POST \
  'http://127.0.0.1:8000/import_data/?ontologies=doid'
```

The last command prompts for the password. Database management endpoints,
including import, Turtle export, Neo4j import, and deletion, use HTTP Basic
authentication. Read endpoints are unauthenticated. The management API also
supports `force_download`, `overwrite`, `rebuild`, and `delete_files` on
`POST /import_data/`; `rebuild` drops the library's tables. Use `/docs` to
export the archive or import it into Neo4j.

The credentials default to `admin` / `admin`; change them before exposing the
service. The CLI's `run-api --user` and `--password` options set different
environment variables and **do not configure** the credentials checked by the
API. Set `OBO_API_USERNAME` and `OBO_API_PASSWORD` in the process environment
instead. Use HTTPS and restrict network access when deploying remotely.

## Docker Compose or Podman Compose

The repository includes a Compose stack with MySQL, Neo4j, phpMyAdmin, and
the API. It builds the API image locally. Install Docker with Compose, or
Podman with a Compose provider, and run these commands from the checkout.
Replace `docker compose` with `podman-compose` (or `podman compose`) below
when using Podman.

The included `.env.template` uses `localhost` and is intended for host-side
connections. Containers must instead use service names and internal ports.
Create a **project-root `.env`** like the following, replacing the example
passwords with strong values:

```dotenv
MYSQL_ROOT_PASSWORD=change_this_root_password
MYSQL_DATABASE=biokb
MYSQL_USER=biokb_user
MYSQL_PASSWORD=change_this_mysql_password
CONNECTION_STR=mysql+pymysql://biokb_user:change_this_mysql_password@mysql:3306/biokb
NEO4J_URI=bolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=change_this_neo4j_password
OBO_API_USERNAME=your_admin_username
OBO_API_PASSWORD=your_strong_password
```

Keep the MySQL credentials in `CONNECTION_STR` consistent with the separate
MySQL variables and URL-encode special characters in the URL. Keep `.env`
private and do not commit credentials.

The supplied Compose file does not pass the API credentials to the container.
Also, the API's database-engine helper reads `CONNECTION_STR` from a `.env`
file in its working directory rather than from the environment alone. Create
`compose.override.yml` with:

```yaml
services:
  obo:
    environment:
      OBO_API_USERNAME: ${OBO_API_USERNAME}
      OBO_API_PASSWORD: ${OBO_API_PASSWORD}
    volumes:
      - ./.env:/code/.env:ro
```

Then start and inspect the stack:

```sh
docker compose -f docker-compose.yml -f compose.override.yml up --build -d
docker compose -f docker-compose.yml -f compose.override.yml ps
docker compose -f docker-compose.yml -f compose.override.yml logs obo
```

Open [API docs](http://localhost:8000/docs), [Neo4j Browser](http://localhost:7474),
or [phpMyAdmin](http://localhost:8081). On the host, MySQL and Neo4j Bolt
default to ports `3306` and `7687`; within the stack use `mysql:3306` and
`neo4j:7687`. The stack starts with no imported ontologies: use the API's
`POST /import_data/` endpoint to populate it. For `/import_neo4j/`, supply the
configured Neo4j password explicitly: the endpoint's password default is
the built-in development password, not `NEO4J_PASSWORD`. Avoid sending
passwords in query strings over untrusted networks.

The Compose file stores MySQL and Neo4j data under `~/.biokb/volumes/` and
mounts a named volume at `/root/.biokb` in the API container for downloads
and exports. Ports can be changed through the variables in the Compose file.
Changing database initialization credentials in `.env` does not necessarily
change credentials in an already initialized persistent database.

Stop the stack without removing its data:

```sh
docker compose -f docker-compose.yml -f compose.override.yml down
```

The stack exposes database and admin interfaces and uses development-oriented
defaults; secure the hosts, ports, credentials, and transport before any
non-local use.

## Development and testing

With [uv](https://docs.astral.sh/uv/) installed:

```sh
uv sync --group dev --group tests
uv run pytest tests/test_api.py tests/test_rdf.py
```

The full suite also includes MySQL and Neo4j integration tests:

```sh
uv run pytest
```

Those tests use Podman Compose and the separate
`podman-compose.test.yml` services. They start and stop containers on host
ports `13306`, `17474`, and `17687`; their database storage is temporary.
Tests requiring a service are skipped if neither `podman-compose` nor
`podman` is available. The MySQL test URL can be overridden with
`BIOKB_TEST_MYSQL_URL`.

## License and attribution

The package metadata declares the MIT license. Ontology data are provided by
their respective maintainers and may have separate licenses and citation
requirements; consult each ontology's metadata and the
[OBO Foundry](https://obofoundry.org/).
