# The single-file queries (file, contract, invoice) and the addFile result through the real application.

import logging
import uuid

from tests.conftest import PDF, add_file, auth, gql, new_tenant, upload

FILE_FIELDS = "id tenant userId name fileCategory fileDownloadUri createdAt attributes { key value }"


def test_file_returns_the_stored_file(client):
    tenant = new_tenant()
    file_id = upload(client, tenant, auth([tenant])).json()["id"]

    r = gql(client, auth([tenant]), f"query($id: UUID!) {{ file(id: $id) {{ {FILE_FIELDS} }} }}", {"id": file_id})

    file = r.json()["data"]["file"]
    assert (file["id"], file["tenant"], file["name"], file["fileCategory"]) == (file_id, tenant, "vertrag", "contract")
    assert uuid.UUID(file["userId"])
    assert file["fileDownloadUri"].endswith(f"/filestore/{file_id}")
    assert {"key": "media_type", "value": "application/pdf"} in file["attributes"]


def test_contract_and_invoice_return_a_file_of_their_category_only(client):
    tenant = new_tenant()
    contract_id = upload(client, tenant, auth([tenant])).json()["id"]
    invoice_id = upload(client, tenant, auth([tenant]), category="invoice").json()["id"]
    query = "query($id: UUID!) { contract(id: $id) { id fileCategory } invoice(id: $id) { id fileCategory } }"

    for file_id, own, other in ((contract_id, "contract", "invoice"), (invoice_id, "invoice", "contract")):
        r = gql(client, auth([tenant]), query, {"id": file_id})

        assert r.json()["data"][own] == {"id": file_id, "fileCategory": own}, r.text
        assert r.json()["data"][other] is None, r.text
        assert [(e["path"], e["message"]) for e in r.json()["errors"]] == [([other], "404: File not found")], r.text


def test_an_unknown_id_is_null_with_a_404_error_logged_at_warn(client, caplog):
    tenant = new_tenant()
    query = "query($id: UUID!) { file(id: $id) { id } invoice(id: $id) { id } contract(id: $id) { id } }"

    with caplog.at_level(logging.WARNING, logger="strawberry.execution"):
        r = gql(client, auth([tenant]), query, {"id": str(uuid.uuid4())})

    assert r.json()["data"] == {"file": None, "invoice": None, "contract": None}, r.text
    assert {e["message"] for e in r.json()["errors"]} == {"404: File not found"}
    records = [rec for rec in caplog.records if rec.name == "strawberry.execution"]
    assert len(records) == 3
    assert all(rec.levelno == logging.WARNING and rec.__dict__["error.stack_trace"] is None for rec in records)


def test_add_file_returns_the_user_id_and_the_stored_attributes(client):
    tenant = new_tenant()
    user_id = str(uuid.uuid4())
    query = ("mutation($file: Upload!, $t: String!, $u: UUID, $a: [AttributeInput!]) {"
             " addFile(file: $file, name: \"x\", fileCategory: \"contract\", tenant: $t, userId: $u, attributes: $a) {"
             " __typename ... on AddFile { userId attributes { key value } } } }")
    stored = [{"key": "orig_file_name", "value": "x"}, {"key": "file_extension", "value": "pdf"},
              {"key": "media_type", "value": "application/pdf"}, {"key": "category_tag", "value": "user"},
              {"key": "file_bytes", "value": str(len(PDF))}]

    for user, expected in ((user_id, user_id), (None, None)):
        r = add_file(client, tenant, [{"key": "category_tag", "value": "user"}], query=query, user_id=user)
        assert r.json() == {"data": {"addFile": {"__typename": "AddFile", "userId": expected, "attributes": stored}}}


def test_the_debug_mutation_read_file_is_not_in_the_schema():
    from app.app import schema
    assert "readFile" not in schema.as_str()
