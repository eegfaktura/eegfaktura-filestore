# The settings read every variable through pydantic: an empty value means the default, the derived
# defaults follow the variables they are built from, and the key file is read from JWT_KEY_FILE or
# JWT_PUBLIC_KEY_FILE.

import pytest

from app.config import Settings

NAMES = ("HTTP_PROTOCOL", "HTTP_HOSTNAME", "HTTP_PORT", "HTTP_FILE_DL_ENDPOINT", "HTTP_FILE_DL_BASE_URI",
         "FILESTORE_LOCAL_BASE_DIR", "FILESTORE_TEMP_DIR", "JWT_KEY_FILE", "JWT_PUBLIC_KEY_FILE", "JWT_AUDIENCE",
         "GRAPHIQL_ENABLED")


@pytest.fixture
def env(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)

    def settings(**values):
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        return Settings()

    return settings


def test_defaults(env):
    s = env()
    assert (s.HTTP_PORT, s.HTTP_FILE_DL_BASE_URI) == (5000, "http://localhost:5000/filestore")
    assert (s.FILESTORE_LOCAL_BASE_DIR, s.FILESTORE_TEMP_DIR) == ("/vfeeg-filestore-data", "/vfeeg-filestore-data/tmp")
    assert (s.JWT_PUBLIC_KEY_FILE, s.JWT_AUDIENCE, s.GRAPHIQL_ENABLED) == ("jwt_pub_key.pem", "account", False)


def test_empty_values_mean_the_default(env):
    s = env(**{name: "" for name in NAMES})
    assert (s.HTTP_PORT, s.HTTP_FILE_DL_BASE_URI) == (5000, "http://localhost:5000/filestore")
    assert (s.FILESTORE_TEMP_DIR, s.JWT_PUBLIC_KEY_FILE, s.GRAPHIQL_ENABLED) == ("/vfeeg-filestore-data/tmp",
                                                                                 "jwt_pub_key.pem", False)


def test_derived_defaults_follow_their_variables(env):
    s = env(HTTP_PROTOCOL="https", HTTP_HOSTNAME="file-store.vfeeg", HTTP_PORT="8443", HTTP_FILE_DL_ENDPOINT="files",
            FILESTORE_LOCAL_BASE_DIR="/data")
    assert s.HTTP_FILE_DL_BASE_URI == "https://file-store.vfeeg:8443/files"
    assert s.FILESTORE_TEMP_DIR == "/data/tmp"


def test_set_values_win_over_the_derived_defaults(env):
    s = env(HTTP_FILE_DL_BASE_URI="https://example.org/dl", FILESTORE_TEMP_DIR="/scratch", GRAPHIQL_ENABLED="true")
    assert (s.HTTP_FILE_DL_BASE_URI, s.FILESTORE_TEMP_DIR, s.GRAPHIQL_ENABLED) == ("https://example.org/dl",
                                                                                  "/scratch", True)


@pytest.mark.parametrize("values,expected", [
    ({"JWT_KEY_FILE": "/etc/a.pem"}, "/etc/a.pem"),
    ({"JWT_PUBLIC_KEY_FILE": "/etc/b.pem"}, "/etc/b.pem"),
    ({"JWT_KEY_FILE": "/etc/a.pem", "JWT_PUBLIC_KEY_FILE": "/etc/b.pem"}, "/etc/b.pem"),  # as before
    ({"JWT_KEY_FILE": "/etc/a.pem", "JWT_PUBLIC_KEY_FILE": ""}, "/etc/a.pem"),
])
def test_the_key_file_is_read_from_either_name(env, values, expected):
    assert env(**values).JWT_PUBLIC_KEY_FILE == expected


@pytest.mark.parametrize("value,enabled", [("true", True), ("TRUE", True), ("True", True), ("false", False),
                                           ("yes", False), ("1", False), (" true", False), ("maybe", False)])
def test_only_true_enables_graphiql(env, value, enabled):
    assert env(GRAPHIQL_ENABLED=value).GRAPHIQL_ENABLED is enabled
