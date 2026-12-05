# deleteFile removes the row and the file. The row goes first (commit), so a file that is already
# missing on disk does not turn a done delete into an error; it is logged. Any other error removing
# the file is still reported.

import logging
import os

from tests.conftest import DELETE_FILE, auth, gql, new_tenant, stored_file, upload

LIST_FILES = "query($t: String!) { files(tenant: $t) { id } }"


def uploaded(client):
    tenant = new_tenant()
    r = upload(client, tenant, auth([tenant]))
    assert r.status_code == 200, r.text
    return tenant, {"id": r.json()["id"]}


def test_delete_file_removes_row_and_file(client):
    tenant, file = uploaded(client)
    path = stored_file(file["id"])
    assert path is not None

    r = gql(client, auth([tenant]), DELETE_FILE, {"id": file["id"]})

    assert r.json()["data"]["deleteFile"] == {"__typename": "DeleteFile", "id": file["id"]}, r.text
    assert gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"] == []
    assert not os.path.exists(path)


def test_delete_file_whose_file_is_gone_still_deletes_and_logs(client, caplog):
    tenant, file = uploaded(client)
    os.remove(stored_file(file["id"]))

    with caplog.at_level(logging.WARNING, logger="app.graphql.resolvers.file_resolver"):
        r = gql(client, auth([tenant]), DELETE_FILE, {"id": file["id"]})

    assert r.json()["data"]["deleteFile"] == {"__typename": "DeleteFile", "id": file["id"]}, r.text
    assert gql(client, auth([tenant]), LIST_FILES, {"t": tenant}).json()["data"]["files"] == []
    assert any(file["id"] in m and "FileNotFoundError" in m for m in caplog.messages), caplog.messages


def test_delete_file_reports_other_errors_removing_the_file(client, monkeypatch):
    tenant, file = uploaded(client)
    path = stored_file(file["id"])
    assert path is not None

    real_remove = os.remove

    def no_permission(file_name, *args, **kwargs):
        # only the stored file of this test; every other path is removed as usual
        if os.path.abspath(file_name) == os.path.abspath(path):
            raise PermissionError(file_name)
        return real_remove(file_name, *args, **kwargs)

    monkeypatch.setattr(os, "remove", no_permission)
    try:
        r = gql(client, auth([tenant]), DELETE_FILE, {"id": file["id"]})
    finally:
        monkeypatch.undo()
        os.remove(path)  # the row is gone; the file would stay in the shared base dir for the session

    assert r.json()["data"] is None and r.json()["errors"], r.text
