# Security basics of the REST and GraphQL endpoints: token required, tenant isolation, fixed file
# categories, and an upload/download round trip for the own tenant.

import base64
import hashlib
import hmac
import json
import os
import time
import uuid

import jwt
import pytest
import sqlalchemy

import app.auth
from app.config import settings
from tests.conftest import ADD_FILE, LIST_FILES, PDF, _private_key, add_file, auth, gql, make_token, new_tenant, stored_file, upload, uploaded


# --- no or invalid token -------------------------------------------------------------------------

def test_download_without_token_is_401(client):
    assert client.get(f"/filestore/{uuid.uuid4()}").status_code == 401


def test_upload_without_token_is_401(client):
    assert upload(client, new_tenant(), headers={}).status_code == 401


def test_graphql_without_token_is_401(client):
    assert gql(client, {}, "{ files(tenant: \"RC100000\") { id } }").status_code == 401


def test_token_without_exp_is_401(client):
    token = jwt.encode({"tenant": ["RC100000"], "aud": "account"}, _private_key, algorithm="RS256")
    r = client.get(f"/filestore/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_expired_token_is_401(client):
    token = make_token(["RC100000"], exp=int(time.time()) - 60)
    r = client.get(f"/filestore/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def test_hs256_token_signed_with_the_public_key_is_401(client):
    # Algorithm confusion: an HS256 token whose HMAC secret is the RS256 public key would validate
    # if HS256 were in the accepted algorithms. PyJWT itself refuses a PEM key as an HMAC secret,
    # which would hide that; the token is therefore signed here by hand (no PyJWT internals patched),
    # so only the algorithms list of app.auth.get_claims keeps it out.
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps({"tenant": ["RC100000"], "aud": "account", "exp": int(time.time()) + 300}).encode())
    signature = hmac.new(app.auth._PUBLIC_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    token = f"{header}.{payload}.{_b64url(signature)}"
    r = client.get(f"/filestore/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_token_with_wrong_audience_is_401(client):
    token = make_token(["RC100000"], aud="eegfaktura-other")
    r = client.get(f"/filestore/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


# --- own tenant: upload and download -------------------------------------------------------------

def test_upload_and_download_own_tenant(client):
    tenant = new_tenant()
    r = upload(client, tenant, auth([tenant]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["file_category"] == "contract"

    r = client.get(f"/filestore/{body['id']}", headers=auth([tenant.lower()]))  # tenant case-insensitive
    assert r.status_code == 200, r.text
    assert r.content == PDF
    assert r.headers["content-type"] == "application/pdf"


def test_a_file_larger_than_one_chunk_is_stored_whole(client):
    tenant = new_tenant()
    content = PDF + os.urandom(2 * 1024 * 1024 + 123)  # the upload is copied in chunks of 1 MiB
    r = client.post(f"/filestore/upload/contract/{tenant}/{uuid.uuid4()}", headers=auth([tenant]),
                    files={"file": ("gross.pdf", content, "application/pdf")})
    assert r.status_code == 200, r.text

    assert client.get(f"/filestore/{r.json()['id']}", headers=auth([tenant])).content == content


def test_download_of_an_unknown_or_missing_file_is_404(client):
    tenant = new_tenant()
    file_id = upload(client, tenant, auth([tenant])).json()["id"]
    os.remove(stored_file(file_id))

    for unknown in (str(uuid.uuid4()), file_id):  # no row; a row whose file is gone from disk
        r = client.get(f"/filestore/{unknown}", headers=auth([tenant]))
        assert (r.status_code, r.json()) == (404, {"detail": "File not found"})


def test_download_of_a_file_without_media_type_is_404(client):
    # a row without its media_type attribute (not written by this service, but possible in old data) answered 500
    tenant = new_tenant()
    file_id = upload(client, tenant, auth([tenant])).json()["id"]
    engine = sqlalchemy.create_engine(settings.DB_DSN)
    try:
        with engine.begin() as connection:
            connection.execute(sqlalchemy.text("DELETE FROM filestore.file_attributes"
                                               " WHERE file_id = :id AND key = 'media_type'"), {"id": file_id})
    finally:
        engine.dispose()

    r = client.get(f"/filestore/{file_id}", headers=auth([tenant]))
    assert (r.status_code, r.json()) == (404, {"detail": "File not found"})


def test_tenant_in_path_case_insensitive(client):
    # the other direction of the check above: lowercase tenant in the path, uppercase in the token
    tenant = new_tenant()
    r = upload(client, tenant.lower(), auth([tenant]))
    assert r.status_code == 200, r.text


# --- other tenant --------------------------------------------------------------------------------

def test_upload_for_other_tenant_is_403(client):
    assert upload(client, new_tenant(), auth([new_tenant()])).status_code == 403


def test_download_of_other_tenants_file_is_403(client):
    owner = new_tenant()
    r = upload(client, owner, auth([owner]))
    assert r.status_code == 200, r.text

    r = client.get(f"/filestore/{r.json()['id']}", headers=auth([new_tenant()]))
    assert r.status_code == 403


def test_graphql_files_of_other_tenant_is_denied(client):
    r = gql(client, auth([new_tenant()]), LIST_FILES, {"t": new_tenant()})
    assert r.status_code == 200
    assert r.json()["errors"][0]["message"] == "403: Tenant not allowed"


def test_graphql_files_lists_own_tenant(client):
    tenant = new_tenant()
    file_id = upload(client, tenant, auth([tenant]), category="invoice").json()["id"]

    r = gql(client, auth([tenant]), "query($t: String!) { files(tenant: $t) { id fileCategory } }", {"t": tenant})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["files"] == [{"id": file_id, "fileCategory": "invoice"}]


def test_superuser_reaches_other_tenant(client):
    # The realm role "superuser" skips the tenant check (Claims.is_superuser, as in the backend).
    owner = new_tenant()
    file_id = upload(client, owner, auth([owner])).json()["id"]
    superuser = {"Authorization": f"Bearer {make_token([new_tenant()], realm_access={'roles': ['superuser']})}"}

    assert client.get(f"/filestore/{file_id}", headers=superuser).status_code == 200
    r = gql(client, superuser, LIST_FILES, {"t": owner})
    assert r.json()["data"]["files"] == [{"id": file_id}]
    assert upload(client, owner, superuser).status_code == 200


# --- GEA: sub-community tenants (GCxxxxxx-00n) share the files of their stem (GCxxxxxx) ----------

def test_gea_sub_community_token_reaches_stem_files(client, gea_stem):
    stem = gea_stem
    r = upload(client, f"{stem}-003", auth([f"{stem}-003"]))  # stored under the stem
    assert r.status_code == 200, r.text
    file_id = r.json()["id"]

    other_sub = auth([f"{stem}-001"])
    assert client.get(f"/filestore/{file_id}", headers=other_sub).status_code == 200
    r = gql(client, other_sub, LIST_FILES, {"t": stem})
    assert r.json()["data"]["files"] == [{"id": file_id}]


def test_gea_stem_token_reaches_sub_community(client, gea_stem):
    stem = gea_stem
    r = upload(client, f"{stem}-002", auth([stem]))
    assert r.status_code == 200, r.text
    file_id = r.json()["id"]

    assert client.get(f"/filestore/{file_id}", headers=auth([stem])).status_code == 200
    r = gql(client, auth([stem]), LIST_FILES, {"t": f"{stem}-002"})
    assert r.json()["data"]["files"] == [{"id": file_id}]


def test_gea_other_stem_is_403(client, gea_stem):
    stem = gea_stem
    file_id = upload(client, stem, auth([stem])).json()["id"]
    other = auth([f"GD{stem[2:]}-001"])  # another stem
    assert client.get(f"/filestore/{file_id}", headers=other).status_code == 403
    assert upload(client, f"{stem}-001", other).status_code == 403


# --- file categories: only contract and invoice --------------------------------------------------

def test_rest_upload_with_unknown_category_is_rejected(client):
    tenant = new_tenant()
    assert upload(client, tenant, auth([tenant]), category="other").status_code == 422


def test_graphql_upload_with_unknown_category_is_rejected(client):
    tenant = new_tenant()
    query = ADD_FILE.replace('fileCategory: "contract"', 'fileCategory: "other"')
    assert query != ADD_FILE
    r = add_file(client, tenant, query=query)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["addFile"] == {"__typename": "AddFileError", "message": "Invalid file category"}


# --- GraphQL addFile with a forbidden attribute ---------------------------------------------------

def test_graphql_upload_with_forbidden_attribute_stores_nothing(client):
    # A default attribute key (here media_type) cannot be set by the client: "Forbidden Attribute",
    # and neither a file row nor a file (stored or temporary) remains.
    tenant = new_tenant()
    upload(client, tenant, auth([tenant]))  # one regular file, so the tenant's storage and container exist
    rows_before = gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"]
    tmp_before = set(os.listdir(settings.FILESTORE_TEMP_DIR))

    r = add_file(client, tenant, [{"key": "member", "value": "1"}, {"key": "media_type", "value": "text/plain"}])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["addFile"] == {"__typename": "AddFileError",
                                           "message": "Forbidden Attribute \"media_type\""}

    assert gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"] == rows_before
    assert set(os.listdir(settings.FILESTORE_TEMP_DIR)) == tmp_before


def test_a_tenant_in_any_case_is_one_storage(client):
    # Tenants compare case-insensitively (CLAUDE.md). Today the upload stores the stem in the caller's case and the
    # lookups compare case-sensitively, so "rc…" and "RC…" got two storages and each listing showed only its own
    # files (known error 261205-mm2, fixed: the stem is stored and searched in upper case).
    tenant = new_tenant()
    lower = upload(client, tenant.lower(), auth([tenant])).json()["id"]
    upper = upload(client, tenant, auth([tenant])).json()["id"]

    assert os.path.dirname(os.path.dirname(stored_file(lower))) == os.path.dirname(os.path.dirname(stored_file(upper)))
    for name in (tenant, tenant.lower()):
        r = gql(client, auth([tenant]), LIST_FILES, {"t": name})
        assert {f["id"] for f in r.json()["data"]["files"]} == {lower, upper}


def test_a_lower_case_upload_is_found_by_an_upper_case_query_in_one_storage(client):
    tenant = new_tenant()
    lower = upload(client, tenant.lower(), auth([tenant])).json()["id"]

    r = gql(client, auth([tenant]), LIST_FILES, {"t": tenant})
    assert [f["id"] for f in r.json()["data"]["files"]] == [lower]

    upper = upload(client, tenant, auth([tenant])).json()["id"]
    engine = sqlalchemy.create_engine(settings.DB_DSN)
    try:
        with engine.connect() as connection:
            storages = connection.execute(
                sqlalchemy.text("SELECT tenant FROM filestore.storages WHERE upper(tenant) = :t"),
                {"t": tenant}).scalars().all()
    finally:
        engine.dispose()
    assert storages == [tenant]  # one storage, stored in upper case
    assert {f["id"] for f in gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"]}         == {lower, upper}


def test_a_lower_case_query_finds_upper_case_data(client):
    tenant, file_id = uploaded(client)

    r = gql(client, auth([tenant]), LIST_FILES, {"t": tenant.lower()})
    assert [f["id"] for f in r.json()["data"]["files"]] == [file_id]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_fastapi_documentation_endpoints_are_not_served(client, path):
    # They would answer without a token (no public unauthenticated endpoints besides the probes).
    assert client.get(path).status_code == 404
