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


import contextlib
import errno
import os.path
import shutil
import time
import urllib.parse
import uuid

import aiofiles
from fastapi import Request, UploadFile

from app.config import settings


def get_file_download_uri(file_id: uuid.UUID):
    return f"{settings.HTTP_FILE_DL_BASE_URI}/{file_id}?{time.time()}"


async def upload_file(source_file_object: UploadFile, target_file_name: str):
    path = os.path.split(target_file_name)[0]

    if not os.path.isdir(path):
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), path
        )

    # in chunks: an upload is not held in memory as a whole
    async with aiofiles.open(target_file_name, "wb") as target_file:
        while chunk := await source_file_object.read(1024 * 1024):
            await target_file.write(chunk)


def discard_files(*file_names: str):
    """Remove the files of a failed upload; each may or may not exist."""
    for file_name in file_names:
        with contextlib.suppress(OSError):
            os.remove(file_name)


def move_file(file_source_name: str, file_target_name: str):

    target_path = os.path.dirname(file_target_name)

    if not os.path.isdir(target_path):
        # 0o750: the service runs as non-root since 1.0.4 and must be able to enter the directories it
        # creates (0o660 has no x bit: the move into a new storage/container failed with EACCES)
        os.makedirs(target_path, 0o750)

    shutil.move(file_source_name, file_target_name)


def check_tmp_dir():
    """Create the directory of the uploads in progress when missing. The storage's base directory above it must
    exist (a volume mount): a missing one raises, so a container without its volume stops at the start."""
    if not os.path.isdir(settings.FILESTORE_TEMP_DIR):
        os.mkdir(settings.FILESTORE_TEMP_DIR, mode=0o750)


def get_absolute_url(url: str, request: Request):
    # test if is absolute URL
    if urllib.parse.urlparse(url).scheme != "":
        # if 0.0.0.0 is in url (placeholder for replacing with current hostname)
        if "://0.0.0.0" in url:
            return url.replace("://0.0.0.0", f"://{request.url.hostname}")

        return url

    else:
        return f"{request.url.scheme}://{request.url.hostname}"

