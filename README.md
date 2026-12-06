# eegfaktura-filestore

> Document/file storage service for the eegfaktura suite.

Stores and serves the suite's documents (e.g. invoices and contracts) together with
their metadata, via REST and GraphQL. Multi-tenant, with a hierarchical layout
(storage → category → container → file) keyed by UUIDs; access is protected by
RS256 JWT validation.

Part of the **eegfaktura** suite — an open-source billing and management platform
for Austrian renewable energy communities (*Erneuerbare-Energiegemeinschaften*, EEG).

## Tech stack

- **Python 3.13**, **FastAPI** + **Strawberry GraphQL**
- **SQLAlchemy 2** (async) + **asyncpg** over **PostgreSQL**; **Alembic** migrations
- **uvicorn** (ASGI); **PyJWT** (RS256); `aiofiles`

## Structure

- `app/` — `app.py` (FastAPI + GraphQL/REST wiring), `auth.py` (JWT validation),
  `config.py`, `upload.py` (the one upload function of REST and GraphQL), `health.py` (`/healthz`, `/readyz`
  probes, without a token; FastAPI's own `/openapi.json`, `/docs` and `/redoc` are switched off), `access_log.py` and `logging_config.py` (logging),
  `models/` (Storage, FileCategory, FileContainer, File, FileAttribute),
  `graphql/`, `rest/routers/filestore.py`, `db/`
- Entry point: `main.py` (uvicorn on `:5000`); `entrypoint.sh` runs Alembic
  migrations, then starts the app

## Build / Run

```bash
pip install -r requirements.txt
python main.py        # or: uvicorn main:application --host 0.0.0.0 --port 5000
```

Docker / compose:

```bash
docker compose up     # entrypoint runs DB migrations first
```

The local `docker-compose.yml` starts PostgreSQL (port 5432, database and user `eegfaktura`, schema `filestore`
created by `postgresql/init-filestore-db.sh`) and the filestore on port 5000. The image contains no JWT key: the
compose file mounts the repository's development key `jwt_pub_key.pem` and points `JWT_KEY_FILE` to it, so only
tokens of the matching development realm are accepted. Files go to `./eegfaktura-filestore-data` (ignored by git).
`.gitattributes` keeps `entrypoint.sh` at LF on Windows checkouts (it fails with CRLF).

## Configuration

Environment variables (names only — never commit secret values; a variable set but empty means its default):

Defaults are those of `app/config.py`; the Docker image sets its own for some (marked "image").

- `DB_HOSTNAME` (`127.0.0.1`; image `postgres`), `DB_PORT` (`5432`), `DB_USERNAME` (`filestore`; image `postgres`),
  `DB_PASSWORD` (empty), `DB_DATABASE` (`filestore`; image `eegfaktura`). The image's `entrypoint.sh` also reads
  `DB_PASSWORD_FILE` (a file holding the password) when `DB_PASSWORD` is not set.
- `HTTP_PROTOCOL` (`http`), `HTTP_HOSTNAME` (`localhost`; image `0.0.0.0`), `HTTP_PORT` (`5000`),
  `HTTP_FILE_DL_ENDPOINT` (`filestore`), `HTTP_FILE_DL_BASE_URI` (default
  `{HTTP_PROTOCOL}://{HTTP_HOSTNAME}:{HTTP_PORT}/{HTTP_FILE_DL_ENDPOINT}`)
- `FILESTORE_LOCAL_BASE_DIR` (`/vfeeg-filestore-data`; image `/eegfaktura-filestore-data`),
  `FILESTORE_TEMP_DIR` (default `{FILESTORE_LOCAL_BASE_DIR}/tmp`, created at the start when missing)
- `JWT_KEY_FILE` (default `jwt_pub_key.pem`; a PEM public key or certificate; the image contains no key;
  `JWT_PUBLIC_KEY_FILE` is still read and wins when both are set), `JWT_AUDIENCE` (`account`)
- `GRAPHIQL_ENABLED` (`false`) — **disable in production**
- `LOG_LEVEL` — `trace`, `debug`, `info` (default), `warn` (`warning` is accepted as `warn`), `error`; an unknown value stops the start.
  The former `APP_LOG_LEVEL` is still read when `LOG_LEVEL` is not set.
- `LOG_FORMAT` — `json` (set in the image: one JSON object per line on stdout, ECS field names) or
  `text` (default when run from source)
- `SERVICE_VERSION` — `service.version` in the log (the release build passes the commit, or the version for a `v*` tag;
  a promoted prod/pilot image keeps its commit, its release version is the image tag)
- `DEPLOYMENT_ENVIRONMENT` — `deployment.environment` on every log line (`local`, `dev`, `pilot`, `prod`); the field is
  left out when not set or blank

Exposed port: **5000**. On-disk layout:
`{FILESTORE_LOCAL_BASE_DIR}/{storage_id}/{container_id}/{file_id}` (UUIDs only).

Provisioning: the first upload of a tenant creates its storage, and the first upload of a category
creates the tenant's container for it (after the tenant check). File categories are a fixed list
(`allowed_file_categories` in `app/file_metadata.py`: `contract`, `invoice`); any other category is
rejected.

## Dependencies

- **PostgreSQL** — file metadata (schema `filestore`)
- **Keycloak** — RS256 public key for JWT validation
- On-disk storage volume

## License

GNU Affero General Public License v3.0 (AGPL-3.0) — see [`LICENSE`](LICENSE).
