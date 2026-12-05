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

import os.path
import uuid
from typing import Iterable, List, Optional, Tuple

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.session import get_session
from app.dependencies import upload_file, move_file, discard_files
from app.models import file_category_model, file_container_model, storage_model, file_model, file_attribute_model

# The columns the names of an upload go to (their sizes are defined in the models): files.name, and
# file_attributes.value for the file name's stem (orig_file_name) and extension (file_extension)
NAME_MAX_LENGTH = file_model.File.name.type.length
ATTRIBUTE_KEY_MAX_LENGTH = file_attribute_model.FileAttribute.key.type.length
ATTRIBUTE_VALUE_MAX_LENGTH = file_attribute_model.FileAttribute.value.type.length
# The attributes every upload gets (store_file); a client may not set them
RESERVED_ATTRIBUTE_KEYS = ("orig_file_name", "file_extension", "media_type", "file_bytes")


def name_error(name: str) -> Optional[str]:
    """Why the name does not fit files.name, or None."""
    if len(name) > NAME_MAX_LENGTH:
        return f"Invalid name: up to {NAME_MAX_LENGTH} characters"
    return None


def file_name_error(file_name: str) -> Optional[str]:
    """Why the stem or the extension of an uploaded file's name does not fit its attribute row, or None."""
    stem, extension = os.path.splitext(file_name)
    if len(stem) > ATTRIBUTE_VALUE_MAX_LENGTH or len(extension[1:]) > ATTRIBUTE_VALUE_MAX_LENGTH:
        return f"Invalid file name: name and extension up to {ATTRIBUTE_VALUE_MAX_LENGTH} characters each"
    return None


async def store_file(file: UploadFile, tenant: str, file_category: str, name: str,
                     user_id: Optional[uuid.UUID],
                     attributes: Iterable[Tuple[str, str]] = ()) -> Tuple[file_model.File,
                                                                       List[file_attribute_model.FileAttribute]]:
    """Store an upload of a checked tenant (the stem) and category: the file row, its attributes (the default
    ones and the given extra ones, in that order, file_bytes last) and the file on disk, committed together.
    Creates the tenant's storage and the category's container on first use. Returns the file row and its
    attribute rows. A failure leaves no file on disk (unless the commit's outcome is unknown)."""
    async with get_session() as s:
        sql_file_category = select(file_category_model.FileCategory) \
            .filter(file_category_model.FileCategory.name == file_category)
        db_file_category = (await s.execute(sql_file_category)).scalars().first()

        if db_file_category is None:
            db_file_category = file_category_model.FileCategory(name=file_category)
            s.add(db_file_category)
            await s.flush()

        file_category_id = db_file_category.id

        sql_file_container = select(file_container_model.FileContainer).options(
            selectinload(file_container_model.FileContainer.storage)) \
            .filter(file_category_id == file_container_model.FileContainer.file_category_id) \
            .filter(tenant == file_container_model.FileContainer.tenant)
        db_file_container = (await s.execute(sql_file_container)).scalars().first()

        db_storage = db_file_container.storage if db_file_container is not None else None

        if db_storage is None:
            # One storage per tenant: reuse it for a new category, create it on the first upload
            # of this (already asserted) tenant
            db_storage = (await s.execute(select(storage_model.Storage)
                                          .filter(storage_model.Storage.tenant == tenant)
                                          .order_by(storage_model.Storage.id))).scalars().first()
        if db_storage is None:
            db_storage = storage_model.Storage(name=f"Community {tenant} default storage", tenant=tenant)
            s.add(db_storage)
            await s.flush()

        str_storage_id = str(db_storage.id)

        if db_file_container is None:
            db_file_container = file_container_model.FileContainer(
                name=f"Community {tenant} default {file_category} container", tenant=tenant,
                file_category=db_file_category,
                storage=db_storage)
            s.add(db_file_container)
            await s.flush()

        str_container_id = str(db_file_container.id)

        db_file = file_model.File(tenant=tenant,
                                  user_id=user_id,
                                  name=name,
                                  file_container=db_file_container)

        s.add(db_file)
        await s.flush()

        tmpfilename = f"{settings.FILESTORE_TEMP_DIR}/{str(db_file.id)}"
        targetfile = f"{settings.FILESTORE_LOCAL_BASE_DIR}/{str_storage_id}/{str_container_id}/{str(db_file.id)}"
        # the attribute rows of this file, also returned
        db_attributes = []

        def add_attribute(key: str, value: str):
            db_attribute = file_attribute_model.FileAttribute(file=db_file, key=key, value=value)
            s.add(db_attribute)
            db_attributes.append(db_attribute)

        try:
            await upload_file(file, tmpfilename)

            add_attribute("orig_file_name", os.path.splitext(file.filename)[0])
            add_attribute("file_extension", os.path.splitext(file.filename)[1][1:])
            add_attribute("media_type", file.content_type)
            for key, value in attributes:
                add_attribute(key, value)

            move_file(tmpfilename, targetfile)

            add_attribute("file_bytes", str(os.path.getsize(targetfile)))

        except BaseException:
            # Nothing is committed yet: leave nothing on disk
            discard_files(tmpfilename, targetfile)
            raise
        try:
            await s.commit()
        except DBAPIError as e:
            # The database refused the rows (the connection is still valid), so no row refers to the file. A lost
            # connection or any other failure here may still have committed: the file then stays, an orphan at worst
            if not e.connection_invalidated:
                discard_files(tmpfilename, targetfile)
            raise

    return db_file, db_attributes
