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

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # a variable set but empty counts as not set (the defaults below and the APP_LOG_LEVEL fallback apply)
    model_config = SettingsConfigDict(env_ignore_empty=True)

    # Every field is read from the environment by pydantic only (no os.environ default next to it), so a
    # Settings() made later, e.g. in a test, sees the same rules.
    # LOG_LEVEL: trace, debug, info, warn, error; the former APP_LOG_LEVEL is still read when LOG_LEVEL is not set
    LOG_LEVEL: str = Field("info", validation_alias=AliasChoices("LOG_LEVEL", "APP_LOG_LEVEL"))
    # LOG_FORMAT: json (the image sets it) or text (default when run from source)
    LOG_FORMAT: str = "text"
    SERVICE_VERSION: str = "dev"
    # deployment.environment on every log line (local, dev, pilot, prod); the field is left out when not set or blank
    DEPLOYMENT_ENVIRONMENT: str = ""
    #Load Database config from ENV
    DB_HOSTNAME: str = "127.0.0.1"
    DB_USERNAME: str = "filestore"
    DB_PASSWORD: str = ""
    DB_DATABASE: str = "filestore"
    DB_PORT: int = 5432

    @property
    def DB_DSN(self) -> str:
        return f"postgresql://{self.DB_USERNAME}:{self.DB_PASSWORD}@{self.DB_HOSTNAME}:{self.DB_PORT}/{self.DB_DATABASE}"

    #HTTP Server Vars
    HTTP_PROTOCOL: str = "http"
    HTTP_HOSTNAME: str = "localhost"
    HTTP_PORT: int = 5000
    HTTP_FILE_DL_ENDPOINT: str = "filestore"
    # default: {HTTP_PROTOCOL}://{HTTP_HOSTNAME}:{HTTP_PORT}/{HTTP_FILE_DL_ENDPOINT}
    HTTP_FILE_DL_BASE_URI: str = ""
    FILESTORE_LOCAL_BASE_DIR: str = "/vfeeg-filestore-data"
    # default: {FILESTORE_LOCAL_BASE_DIR}/tmp
    FILESTORE_TEMP_DIR: str = ""

    # JWT_KEY_FILE (documented); the field's own name JWT_PUBLIC_KEY_FILE is still read and wins when both are set
    JWT_PUBLIC_KEY_FILE: str = Field("jwt_pub_key.pem",
                                     validation_alias=AliasChoices("JWT_PUBLIC_KEY_FILE", "JWT_KEY_FILE"))
    JWT_AUDIENCE: str = "account"
    GRAPHIQL_ENABLED: bool = False

    # here and not in the default above: the settings read the environment themselves
    # only "true" (any case) turns GraphiQL on; any other value means off, never a start failure
    @field_validator("GRAPHIQL_ENABLED", mode="before")
    @classmethod
    def _graphiql_enabled(cls, value) -> bool:
        return str(value).lower() == "true"

    @field_validator("DEPLOYMENT_ENVIRONMENT")
    @classmethod
    def _trim_deployment_environment(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _derived_defaults(self) -> "Settings":
        if not self.HTTP_FILE_DL_BASE_URI:
            self.HTTP_FILE_DL_BASE_URI = (f"{self.HTTP_PROTOCOL}://{self.HTTP_HOSTNAME}:{self.HTTP_PORT}"
                                          f"/{self.HTTP_FILE_DL_ENDPOINT}")
        if not self.FILESTORE_TEMP_DIR:
            self.FILESTORE_TEMP_DIR = f"{self.FILESTORE_LOCAL_BASE_DIR}/tmp"
        return self

settings = Settings()

