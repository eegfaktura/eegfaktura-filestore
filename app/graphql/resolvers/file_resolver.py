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
import logging
import os
import typing
import uuid

from app.file_metadata import allowed_media_types, allowed_file_categories
from fastapi import HTTPException, UploadFile
from sqlalchemy import select, delete
from sqlalchemy.orm import load_only, selectinload, contains_eager

from app.config import settings

from app.db.session import get_session
from app.dependencies import get_absolute_url
from app.graphql.scalars.attribute_scalar import AttributeInput
from app.models import file_container_model, file_category_model, file_model, file_attribute_model, storage_model
from app.graphql.scalars.file_scalar import File, AddFile, AddFileError, DeleteFile, DeleteFileError
from app.upload import (ATTRIBUTE_KEY_MAX_LENGTH, ATTRIBUTE_VALUE_MAX_LENGTH, RESERVED_ATTRIBUTE_KEYS,
                        file_name_error, name_error, store_file)

logger = logging.getLogger(__name__)


def _to_file(file: file_model.File, request) -> File:
    """The GraphQL File of a row loaded with its attributes, container and category."""
    return File(id=file.id,
                tenant=file.tenant,
                user_id=file.user_id,
                name=file.name,
                created_at=file.created_at,
                attributes=file.file_attributes,
                file_category=file.file_container.file_category.name,
                file_download_uri=get_absolute_url(f"{settings.HTTP_FILE_DL_BASE_URI}/{file.id}", request))


async def get_files(tenant: str, info, attributes: typing.List[AttributeInput], category: str, user_id: uuid.UUID,
                    limit: int, offset: int = 0):
    """
    Get all files for community
    :param tenant: Community id to search for files
    :param info:
    :param limit: limit the amount of returned elements
    :param attributes: attributes list the file entry must have
    :return: Commmunity file list
    """
    tenant = info.context["claims"].assert_tenant(tenant)

    async with get_session() as s:

        filequery = (
            select(file_model.File)
            .join(file_model.File.file_container)
            .join(file_container_model.FileContainer.file_category)
            .options(load_only(file_model.File.tenant,
                               file_model.File.user_id,
                               file_model.File.created_at,
                               file_model.File.name),
                     selectinload(file_model.File.file_attributes)
                     .options(load_only(file_attribute_model.FileAttribute.key,
                                        file_attribute_model.FileAttribute.value)),
                     contains_eager(file_model.File.file_container)
                     .contains_eager(file_container_model.FileContainer.file_category))
            .filter(file_model.File.tenant == tenant)
            .order_by(file_model.File.created_at.desc())
            .execution_options(populate_existing=True)
        )

        if category:
            filequery = filequery.filter(file_container_model.FileContainer.file_category.has(name=category))

        # if search attributes are provided
        if attributes is not None:
            # iterate over the list
            for attribute in attributes:
                # if attribute value is not provided
                if not attribute.value:
                    # filter only each attribute key
                    filequery = filequery.filter(file_model.File.file_attributes.any(key=attribute.key))
                else:
                    # else filter attribute key and value
                    filequery = filequery.filter(
                        file_model.File.file_attributes.any(key=attribute.key, value=attribute.value))

        if user_id is not None:
            filequery = filequery.filter(file_model.File.user_id == user_id)

        filequery = filequery.limit(limit)

        # if offset is provided
        if offset:
            filequery = filequery.offset(offset)

        # execute the query
        db_files = (await s.execute(filequery)).scalars()

    return [_to_file(file, info.context["request"]) for file in db_files]


async def get_file(info, id: uuid.UUID, category: str = ""):
    """
    Get file specified by id
    :param info:
    :param id: File uuid
    :param category: file category to filter
    :return: Specified file
    """
    async with get_session() as s:
        # joined, so the category filter below applies to this file's category
        filequery = select(file_model.File) \
            .join(file_model.File.file_container) \
            .join(file_container_model.FileContainer.file_category) \
            .options(load_only(file_model.File.tenant,
                               file_model.File.user_id,
                               file_model.File.created_at,
                               file_model.File.name),
                     contains_eager(file_model.File.file_container)
                     .contains_eager(file_container_model.FileContainer.file_category),
                     selectinload(file_model.File.file_attributes)
                     .options(load_only(file_attribute_model.FileAttribute.key,
                                        file_attribute_model.FileAttribute.value))) \
            .filter(file_model.File.id == id)

        if category:
            filequery = filequery.filter(file_category_model.FileCategory.name == category)

        file = (await s.execute(filequery)).scalars().unique().one_or_none()

    if file is None:
        # an expected error: null with an entry in errors, logged at warn without a stack trace
        raise HTTPException(status_code=404, detail="File not found")

    info.context["claims"].assert_tenant(file.tenant)

    return _to_file(file, info.context["request"])


async def add_file(info, file: UploadFile, name: str, file_category: str, tenant: str,
                   attributes: typing.List[AttributeInput] = None, user_id: uuid.UUID = None):
    """
    Add File
    """
    tenant = info.context["claims"].assert_tenant(tenant)

    try:
        # first check if filetype is allowed to upload
        if file.content_type not in allowed_media_types:
            return AddFileError(message="Invalid content_type")

        if file_category not in allowed_file_categories:
            return AddFileError(message="Invalid file category")

        # Do not allow to override default attributes, and only names and attributes the tables take (key
        # unique per file, up to 128 characters, a value up to 512); checked before anything is written
        # (the upload would otherwise leave its temporary file behind)
        error = (name is not None and name_error(name)) or file_name_error(file.filename)
        if error:
            return AddFileError(message=error)
        keys = set()
        for attribute in attributes or []:
            if attribute.key in RESERVED_ATTRIBUTE_KEYS:
                return AddFileError(message=f"Forbidden Attribute \"{attribute.key}\"")
            if (len(attribute.key) > ATTRIBUTE_KEY_MAX_LENGTH or attribute.value is None
                    or len(attribute.value) > ATTRIBUTE_VALUE_MAX_LENGTH):
                return AddFileError(message=f"Invalid Attribute: key up to {ATTRIBUTE_KEY_MAX_LENGTH}, "
                                            f"value up to {ATTRIBUTE_VALUE_MAX_LENGTH} characters")
            if attribute.key in keys:
                return AddFileError(message=f"Duplicate Attribute \"{attribute.key}\"")
            keys.add(attribute.key)

        # the extra attributes (the forbidden keys are rejected above)
        db_file, db_attributes = await store_file(file, tenant, file_category, name, user_id,
                                                  [(a.key, a.value) for a in attributes or []])

        return AddFile(id=db_file.id,
                       user_id=db_file.user_id,
                       name=db_file.name,
                       created_at=db_file.created_at,
                       attributes=db_attributes,
                       file_category=file_category,
                       file_download_uri=get_absolute_url(f"{settings.HTTP_FILE_DL_BASE_URI}/{db_file.id}",
                                                          info.context["request"]))

    except FileNotFoundError as fnfe:
        # TODO Log error
        return AddFileError(message=f"{fnfe.strerror}  {fnfe.filename}")


async def delete_file(info, id: uuid.UUID):
    """
    Delete file specified by id
    :param id: File uuid
    :return: Specified file
    """
    async with get_session() as s:
        filequery = select(file_model.File) \
            .options(load_only(file_model.File.tenant,
                               file_model.File.user_id,
                               file_model.File.created_at,
                               file_model.File.name,
                               file_model.File.file_container_id)) \
            .filter(file_model.File.id == id)

        file = (await s.execute(filequery)).scalars().unique().first()

        if file is None:
            return DeleteFileError(message=f"Unable to find file with id {id}")

        info.context["claims"].assert_tenant(file.tenant)

        # The file lives in its container's storage; a tenant may have more than one storage
        storagequery = select(storage_model.Storage) \
            .options(load_only(storage_model.Storage.id)) \
            .join(file_container_model.FileContainer,
                  file_container_model.FileContainer.storage_id == storage_model.Storage.id) \
            .filter(file_container_model.FileContainer.id == file.file_container_id)

        storage = (await s.execute(storagequery)).scalars().unique().first()

        if storage is None:
            return DeleteFileError(message=f"Unable to find storage for RC {file.tenant}")

        # Delete all related attributes
        await s.execute(delete(file_attribute_model.FileAttribute).where(file_attribute_model.FileAttribute.file_id == id))

        await s.delete(file)
        await s.commit()

    # Delete file from Filesystem. The row is gone already: a file that is missing on disk counts as deleted and is
    # logged (ids only); any other error (e.g. no permission) is still reported to the client
    try:
        os.remove(f"{settings.FILESTORE_LOCAL_BASE_DIR}/{storage.id}/{file.file_container_id}/{file.id}")
    except FileNotFoundError as e:
        logger.warning("deleteFile: file %s (storage %s, container %s) not removed from disk: %s",
                       file.id, storage.id, file.file_container_id, type(e).__name__)

    return DeleteFile(id=file.id)
