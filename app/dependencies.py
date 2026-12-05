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
import time

import aiofiles
import shutil
import urllib

import uuid

from fastapi import UploadFile

from app.config import settings

from fastapi import Request


def get_file_download_uri(file_id: uuid.UUID, caching: bool = False):
    return f"{settings.HTTP_FILE_DL_BASE_URI}/{file_id}" \
           f"{'' if caching else '?' + str(time.time())}"


async def upload_file(source_file_object: UploadFile, target_file_name: str):
    path = os.path.split(target_file_name)[0]

    if not os.path.isdir(path):
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), path
        )

    async with aiofiles.open(target_file_name, "wb") as target_file:
        content = await source_file_object.read()
        await target_file.write(content)


def delete_file(file_name: str):
    if not os.path.isfile(file_name):
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), file_name
        )

    os.remove(file_name)


def discard_files(*file_names: str):
    """Remove the files of a failed upload; each may or may not exist."""
    for file_name in file_names:
        with contextlib.suppress(OSError):
            os.remove(file_name)


def move_file(file_source_name: str, file_target_name: str, overwrite: bool = True):

    target_path = os.path.dirname(file_target_name)

    if not os.path.isfile(file_source_name):
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), file_source_name
        )

    if not overwrite and os.path.isfile(file_target_name):
        raise FileExistsError(
            errno.EEXIST, os.strerror(errno.EEXIST), file_target_name
        )

    if not os.path.isdir(target_path):
        # 0o750: the service runs as non-root since 1.0.4 and must be able to enter the directories it
        # creates (0o660 has no x bit: the move into a new storage/container failed with EACCES)
        os.makedirs(target_path, 0o750)

    shutil.move(file_source_name, file_target_name)


def check_tmp_dir():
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

