# A failed upload leaves nothing behind: attributes the table does not take are rejected before
# anything is written, and when the commit fails anyway, neither the stored nor the temporary file
# remains on disk.

import os
import uuid

import pytest
from sqlalchemy.exc import DBAPIError

from app.config import settings
from tests.conftest import ADD_FILE, PDF, add_file, auth, gql, new_tenant, upload

LIST_FILES = "query($t: String!) { files(tenant: $t) { id } }"


def files_on_disk():
    return {os.path.join(d, f) for d, _, names in os.walk(settings.FILESTORE_LOCAL_BASE_DIR) for f in names}


def tenant_with_one_file(client):
    # One regular file, so the tenant's storage and container directories exist
    tenant = new_tenant()
    assert upload(client, tenant, auth([tenant])).status_code == 200
    return tenant


def file_rows(client, tenant):
    return gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"]


@pytest.mark.parametrize("attributes, message", [
    ([{"key": "member", "value": "1"}, {"key": "member", "value": "2"}], "Duplicate Attribute \"member\""),
    ([{"key": "k" * 129, "value": "1"}], "Invalid Attribute: key up to 128, value up to 512 characters"),
    ([{"key": "member", "value": "v" * 513}], "Invalid Attribute: key up to 128, value up to 512 characters"),
], ids=["duplicate-key", "key-too-long", "value-too-long"])
def test_graphql_upload_with_invalid_attributes_stores_nothing(client, attributes, message):
    tenant = tenant_with_one_file(client)
    rows_before, disk_before = file_rows(client, tenant), files_on_disk()

    r = add_file(client, tenant, attributes)

    assert r.status_code == 200, r.text
    assert r.json()["data"]["addFile"] == {"__typename": "AddFileError", "message": message}
    assert file_rows(client, tenant) == rows_before
    assert files_on_disk() == disk_before


def test_graphql_upload_failing_at_commit_leaves_no_file(client, no_name_limits):
    # With the length checks lifted, the file extension (attribute value, up to 512 characters) fails at the commit
    tenant = tenant_with_one_file(client)
    rows_before, disk_before = file_rows(client, tenant), files_on_disk()

    r = add_file(client, tenant, filename="x." + "p" * 600)

    assert r.json()["data"] is None and r.json()["errors"][0]["path"] == ["addFile"], r.text
    assert file_rows(client, tenant) == rows_before
    assert files_on_disk() == disk_before


def test_rest_upload_failing_at_commit_leaves_no_file(client, no_name_limits):
    # With the length checks lifted, the file extension (attribute value, up to 512 characters) fails at the commit
    tenant = tenant_with_one_file(client)
    disk_before = files_on_disk()

    with pytest.raises(DBAPIError):
        client.post(f"/filestore/upload/contract/{tenant}/{uuid.uuid4()}",
                    headers=auth([tenant]),
                    files={"file": ("x." + "p" * 600, PDF, "application/pdf")})

    assert files_on_disk() == disk_before


def test_graphql_upload_with_too_long_name_stores_nothing(client):
    tenant = tenant_with_one_file(client)
    rows_before, disk_before = file_rows(client, tenant), files_on_disk()
    query = ADD_FILE.replace('name: "x"', 'name: "' + "n" * 129 + '"')
    assert query != ADD_FILE

    r = add_file(client, tenant, query=query)

    assert r.json()["data"]["addFile"] == {"__typename": "AddFileError",
                                           "message": "Invalid name: up to 128 characters"}, r.text
    assert file_rows(client, tenant) == rows_before
    assert files_on_disk() == disk_before


@pytest.mark.parametrize("filename, detail", [
    ("n" * 129 + ".pdf", "Invalid name: up to 128 characters"),
    ("x." + "p" * 513, "Invalid file name: name and extension up to 512 characters each"),
], ids=["name-too-long", "extension-too-long"])
def test_rest_upload_with_too_long_file_name_is_400_and_stores_nothing(client, filename, detail):
    tenant = tenant_with_one_file(client)
    rows_before, disk_before = file_rows(client, tenant), files_on_disk()

    r = client.post(f"/filestore/upload/contract/{tenant}/{uuid.uuid4()}", headers=auth([tenant]),
                    files={"file": (filename, PDF, "application/pdf")})

    assert (r.status_code, r.json()) == (400, {"detail": detail})
    assert file_rows(client, tenant) == rows_before
    assert files_on_disk() == disk_before


def test_rest_upload_with_longest_file_name_is_stored(client):
    tenant = new_tenant()
    r = client.post(f"/filestore/upload/contract/{tenant}/{uuid.uuid4()}", headers=auth([tenant]),
                    files={"file": ("n" * 128 + ".pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("filename", ["n" * 513 + ".pdf", "x." + "p" * 513], ids=["stem-too-long", "extension-too-long"])
def test_graphql_upload_with_too_long_file_name_stores_nothing(client, filename):
    tenant = tenant_with_one_file(client)
    rows_before, disk_before = file_rows(client, tenant), files_on_disk()

    r = add_file(client, tenant, filename=filename)

    assert r.json()["data"]["addFile"] == {
        "__typename": "AddFileError",
        "message": "Invalid file name: name and extension up to 512 characters each"}, r.text
    assert file_rows(client, tenant) == rows_before
    assert files_on_disk() == disk_before
