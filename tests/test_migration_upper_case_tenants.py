# The data migration that upper-cases tenants stored before 1.3.0 (tracking filestore 261205-mm2).

import importlib.util
import os
import uuid

import sqlalchemy

from app.config import settings
from tests.conftest import REPO, delete_tenant, new_tenant

_path = os.path.join(REPO, "alembic", "versions", "7b3d9a41c8e2_upper_case_the_stored_tenants.py")
_spec = importlib.util.spec_from_file_location("upper_case_the_stored_tenants", _path)
migration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migration)


def test_the_migration_upper_cases_lower_case_tenants_and_is_idempotent():
    tenant = new_tenant()
    lower = tenant.lower()
    category, storage, container, file_id = (str(uuid.uuid4()) for _ in range(4))
    engine = sqlalchemy.create_engine(settings.DB_DSN)
    try:
        with engine.begin() as c:
            c.execute(sqlalchemy.text("INSERT INTO filestore.file_categories (id, name) VALUES (:i, 'mig-test')"),
                      {"i": category})
            c.execute(sqlalchemy.text("INSERT INTO filestore.storages (id, tenant) VALUES (:i, :t)"),
                      {"i": storage, "t": lower})
            c.execute(sqlalchemy.text("INSERT INTO filestore.file_containers (id, tenant, file_category_id, storage_id)"
                                      " VALUES (:i, :t, :c, :s)"), {"i": container, "t": lower, "c": category, "s": storage})
            c.execute(sqlalchemy.text("INSERT INTO filestore.files (id, tenant, file_container_id) VALUES (:i, :t, :c)"),
                      {"i": file_id, "t": lower, "c": container})

        for _ in range(2):  # the second run changes nothing
            with engine.begin() as c:
                for statement in migration.upper_case_statements():
                    c.execute(sqlalchemy.text(statement))
            with engine.connect() as c:
                found = {table: c.execute(sqlalchemy.text(f"SELECT tenant FROM filestore.{table} WHERE id IN"
                                                          " (:s, :c, :f)"), {"s": storage, "c": container, "f": file_id})
                         .scalars().all() for table in migration.TABLES}
            assert found == {table: [tenant] for table in migration.TABLES}
    finally:
        delete_tenant(tenant)
        delete_tenant(lower)
        with engine.begin() as c:
            c.execute(sqlalchemy.text("DELETE FROM filestore.file_categories WHERE id = :i"), {"i": category})
        engine.dispose()
