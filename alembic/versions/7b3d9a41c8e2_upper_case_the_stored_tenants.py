# vfeeg-filestor File handling for eegFaktura
# Copyright (C) 2023  Matthias Poettinger
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#

"""Upper-case the stored tenants

Data only, no schema change. A tenant is stored and searched in upper case since 1.3.0 (tracking filestore
261205-mm2); rows written earlier in the caller's spelling (e.g. "rc100100") would no longer be found and a second
storage would be created. This sets storages, file_containers and files to upper case. Idempotent: only rows that are
not upper case are touched.

The tenant columns are VARCHAR(8) and tenant ids are ASCII, so upper() does not lengthen a value. No unique constraint
involves a tenant, so nothing can collide. Two storages that differ only in case simply stay two rows: merging them is
not done; their files stay reachable by id (file paths use ids only).

Revision ID: 7b3d9a41c8e2
Revises: c40127f5c680
Create Date: 2026-12-06 12:00:00.000000

"""
from alembic import op

# revision identifiers, used by Alembic.
revision = '7b3d9a41c8e2'
down_revision = 'c40127f5c680'
branch_labels = None
depends_on = None

TABLES = ('storages', 'file_containers', 'files')


def upper_case_statements() -> list[str]:
    return [f'UPDATE filestore.{table} SET tenant = upper(tenant) WHERE tenant <> upper(tenant)' for table in TABLES]


def upgrade() -> None:
    for statement in upper_case_statements():
        op.execute(statement)


def downgrade() -> None:
    # Nothing to do: the former spelling is not recoverable, and the code before 1.3.0 reads upper case fine.
    pass
