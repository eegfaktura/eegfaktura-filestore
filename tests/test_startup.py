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

# The temporary upload directory is created at startup (lifespan), not at import, and only below an existing
# storage base directory.

import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.app import create_app
from app.config import settings
from tests.conftest import REPO


def test_import_does_not_touch_the_disk(tmp_path):
    # what the CI's unit job does: no volume, the base directory does not exist
    base = tmp_path / "missing-base"
    env = dict(os.environ, FILESTORE_LOCAL_BASE_DIR=str(base))
    env.pop("FILESTORE_TEMP_DIR", None)
    r = subprocess.run([sys.executable, "-c", "import main"], cwd=REPO, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert not base.exists()


def test_creating_the_app_does_not_touch_the_disk_but_startup_creates_the_temp_dir(tmp_path, monkeypatch):
    temp = tmp_path / "data" / "tmp"
    monkeypatch.setattr(settings, "FILESTORE_TEMP_DIR", str(temp))
    (tmp_path / "data").mkdir()
    app = create_app()
    assert not temp.exists()
    with TestClient(app):
        assert temp.is_dir()


def test_startup_stops_when_the_base_directory_is_missing(tmp_path, monkeypatch):
    base = tmp_path / "no-volume"
    monkeypatch.setattr(settings, "FILESTORE_TEMP_DIR", str(base / "tmp"))
    with pytest.raises(FileNotFoundError):
        with TestClient(create_app()):
            pass
    assert not base.exists()
