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
  `config.py`, `models/` (Storage, FileCategory, FileContainer, File, FileAttribute),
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
On Windows, check out with LF line endings (`entrypoint.sh` fails with CRLF).

## Configuration

Environment variables (names only — never commit secret values; a variable set but empty means its default):

- `DB_HOSTNAME`, `DB_PORT`, `DB_USERNAME`, `DB_PASSWORD`, `DB_DATABASE`
- `HTTP_PROTOCOL`, `HTTP_HOSTNAME`, `HTTP_PORT` (default `5000`),
  `HTTP_FILE_DL_ENDPOINT`, `HTTP_FILE_DL_BASE_URI`
- `FILESTORE_LOCAL_BASE_DIR`, `FILESTORE_TEMP_DIR`
- `JWT_KEY_FILE` (a PEM public key or certificate; `JWT_PUBLIC_KEY_FILE` is still read and wins when both
  are set), `JWT_AUDIENCE`
- `GRAPHIQL_ENABLED` — **disable in production**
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
