# vfeeg-filestor File handling for eegFaktura
# Copyright (C) 2026  Matthias Martetschläger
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

from sqlalchemy import select
from sqlalchemy.orm import contains_eager, load_only, selectinload

from app.models import file_attribute_model, file_container_model, file_model


def select_files():
    """The query "file with its container, category and attributes": File joined with its container and the
    container's category (both loaded, so a filter on the category applies to the file's own), the attributes
    loaded with key and value. The caller adds filters, order and limit."""
    return (
        select(file_model.File)
        .join(file_model.File.file_container)
        .join(file_container_model.FileContainer.file_category)
        .options(load_only(file_model.File.tenant,
                           file_model.File.user_id,
                           file_model.File.created_at,
                           file_model.File.name,
                           file_model.File.file_container_id),
                 selectinload(file_model.File.file_attributes)
                 .options(load_only(file_attribute_model.FileAttribute.key,
                                    file_attribute_model.FileAttribute.value)),
                 contains_eager(file_model.File.file_container)
                 .contains_eager(file_container_model.FileContainer.file_category))
    )
