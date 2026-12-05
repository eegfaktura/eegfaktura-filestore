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
import os.path
import urllib.parse
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import contains_eager, selectinload
from starlette.responses import JSONResponse

from app.auth import Claims, get_claims
from app.config import settings
from app.db.session import get_session
from app.dependencies import get_file_download_uri
from app.file_metadata import allowed_media_types
from app.models import file_model
from app.upload import file_name_error, name_error, store_file

from app.rest.models.default import ErrorMessage
from app.rest.models.file_model import FileCategoryEnum, FileUploadResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/",
    response_model=ErrorMessage,
    responses={
        400: {"model": ErrorMessage, "description": "Error Message"}
    }
)
async def endpoint_without_parameters(claims: Claims = Depends(get_claims)):
    return JSONResponse(status_code=400, content={"detail": "No parameter given"})


@router.get(
    "/{file_id}",
    response_class=FileResponse,
    responses={
        404: {"model": ErrorMessage, "description": "File not found error message"},
        200: {
            "description": "File download",
            "content": {content_type: {"schema":{"type": "string", "format": "binary"}} for content_type in
                        allowed_media_types}
        }
    }
)
async def download_file(file_id: uuid.UUID, claims: Claims = Depends(get_claims)):
    async with get_session() as s:
        file = (await s.execute(
            select(file_model.File)
            .join(file_model.File.file_container)
            .options(contains_eager(file_model.File.file_container), selectinload(file_model.File.file_attributes))
            .filter(file_model.File.id == file_id))).scalar()

    if file is None:
        raise HTTPException(status_code=404, detail="File not found")

    claims.assert_tenant(file.tenant)

    attributes = {attribute.key: attribute.value for attribute in file.file_attributes}
    if attributes.get("file_extension") is None or attributes.get("media_type") is None:
        raise HTTPException(status_code=404, detail="File not found")

    storage_id, container_id = file.file_container.storage_id, file.file_container_id
    path = f"{settings.FILESTORE_LOCAL_BASE_DIR}/{storage_id}/{container_id}/{file_id}"
    if not os.path.isfile(path):
        logger.warning("download: file missing on disk: storage %s, container %s, file %s",
                       storage_id, container_id, file_id)
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path,
        media_type=attributes["media_type"],
        filename=urllib.parse.quote(file.name + "." + attributes["file_extension"]),
    )


@router.post(
    "/upload/{file_category}/{tenant}/{user_id}",
    response_model=FileUploadResponse,
    responses={
        400: {"model": ErrorMessage, "description": "Issues during file creation"},
        200: {
            "description": "User document upload",
            "content": {
                "application/json": {
                    "example": {
                        "id": "01234567-89ab-cdef-dead-beef01234567",
                        "name": "Hugo",
                        "created_at": "2023-05-09T10:54:40.219113",
                        "file_category": "invoice",
                        "file_download_uri": "http://192.168.108.13:5000/filestore/01234567-89ab-cdef-dead-beef01234567?2023-05-09 10:54:40.258317"
                    }
                }
            }
        }
    }
)
async def add_user_file(file: UploadFile, file_category: FileCategoryEnum, tenant: str,
                        user_id: uuid.UUID,
                        claims: Claims = Depends(get_claims)) -> FileUploadResponse:
    """ Add file """
    tenant = claims.assert_tenant(tenant)
    file_category = file_category.value

    try:
        # first check if filetype is allowed to upload
        if file.content_type not in allowed_media_types:
            raise HTTPException(status_code=400, detail="Invalid content_type")

        name = os.path.splitext(file.filename)[0]
        # checked before anything is written (the database would refuse it at the commit); the name is the stem,
        # so the stem is checked twice and only the extension part of file_name_error can still fire
        error = name_error(name) or file_name_error(file.filename)
        if error:
            raise HTTPException(status_code=400, detail=error)

        db_file, _ = await store_file(file, tenant, file_category, name, user_id)

        return FileUploadResponse(id=db_file.id, name=db_file.name, created_at=db_file.created_at,
                                  file_category=file_category, file_download_uri=get_file_download_uri(db_file.id))

    except FileNotFoundError as fnfe:
        # TODO Log error
        raise HTTPException(status_code=400, detail=f"{fnfe.strerror} {fnfe.filename}") from fnfe
