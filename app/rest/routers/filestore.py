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
import urllib

import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.responses import JSONResponse

from app.auth import Claims, get_claims, base_tenant
from app.config import settings
from app.dependencies import get_file_download_metadata, get_file_download_uri
from app.file_metadata import allowed_media_types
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
async def endoint_without_parameters(claims: Claims = Depends(get_claims)):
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
    metadata = await get_file_download_metadata(file_id)

    # Test if file entry was found
    if not metadata:
        raise HTTPException(status_code=404, detail="File not found 1")

    claims.assert_tenant(metadata["tenant"])

    # Test if file container is present
    if "file_container_id" not in metadata or \
            metadata["file_container_id"] is None:
        raise HTTPException(status_code=404, detail="File not found 2")

    # Test if file container is present
    if "storage_id" not in metadata or \
            metadata["storage_id"] is None:
        raise HTTPException(status_code=404, detail="File not found 3")

    # Test if file extension is present
    if "file_attributes" not in metadata or \
            metadata["file_attributes"] is None or \
            "file_extension" not in metadata["file_attributes"] or \
            metadata["file_attributes"]["file_extension"] is None:
        raise HTTPException(status_code=404, detail="File not found 4")

    if not os.path.isdir(settings.FILESTORE_LOCAL_BASE_DIR):
        raise HTTPException(status_code=404, detail="File not found 5")

    if not os.path.isdir(settings.FILESTORE_LOCAL_BASE_DIR + "/" + str(metadata["storage_id"])):
        raise HTTPException(status_code=404, detail="File not found 6")

    if not os.path.isdir(settings.FILESTORE_LOCAL_BASE_DIR + "/" + str(metadata["storage_id"]) + "/" + str(
            metadata["file_container_id"])):
        raise HTTPException(status_code=404, detail="File not found 7")

    if not os.path.isfile(
            settings.FILESTORE_LOCAL_BASE_DIR + "/" + str(metadata["storage_id"]) + "/" + str(
                metadata["file_container_id"]) + "/" + str(file_id)):
        logger.warning("download: file missing on disk: storage %s, container %s, file %s",
                       metadata["storage_id"], metadata["file_container_id"], file_id)
        raise HTTPException(status_code=404, detail="File not found 8")

    return FileResponse(
        settings.FILESTORE_LOCAL_BASE_DIR + "/" + str(metadata["storage_id"]) + "/" + str(
            metadata["file_container_id"]) + "/" + str(file_id),
        media_type=metadata["file_attributes"]["media_type"],
        filename=urllib.parse.quote(metadata["name"] + "." + metadata["file_attributes"]["file_extension"]),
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
    claims.assert_tenant(tenant)
    tenant = base_tenant(tenant)
    file_category = file_category.value

    try:
        # first check if filetype is allowed to upload
        if file.content_type not in allowed_media_types:
            raise HTTPException(status_code=400, detail="Invalid content_type")

        name = os.path.splitext(file.filename)[0]
        # checked before anything is written (the database would refuse it at the commit)
        error = name_error(name) or file_name_error(file.filename)
        if error:
            raise HTTPException(status_code=400, detail=error)

        db_file, _ = await store_file(file, tenant, file_category, name, user_id)

        file_dict = db_file.as_dict()
        file_dict["file_category"] = file_category
        file_dict["file_download_uri"] = get_file_download_uri(file_dict["id"])

        del file_dict["file_container_id"]
        del file_dict["tenant"]

        return FileUploadResponse(**file_dict)

    except FileNotFoundError as fnfe:
        # TODO Log error
        raise HTTPException(status_code=400, detail=f"{fnfe.strerror} {fnfe.filename}") from fnfe
