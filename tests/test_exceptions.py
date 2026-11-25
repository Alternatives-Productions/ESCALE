"""Tests for custom exception classes."""

from escale.core.exceptions import (
    EscaleError,
    NamingError,
    VersionError,
    ProjectNotFoundError,
    EntityExistsError,
    PublishError,
    ConfigError,
    MediaError,
)


def test_naming_error_is_escale_error():
    err = NamingError("bad name")
    assert isinstance(err, EscaleError)
    assert str(err) == "bad name"


def test_version_error_is_escale_error():
    err = VersionError("no versions")
    assert isinstance(err, EscaleError)
    assert str(err) == "no versions"


def test_project_not_found_error_is_escale_error():
    err = ProjectNotFoundError("/fake/path")
    assert isinstance(err, EscaleError)
    assert str(err) == "/fake/path"


def test_entity_exists_error_is_escale_error():
    err = EntityExistsError("already exists")
    assert isinstance(err, EscaleError)


def test_publish_error_is_escale_error():
    err = PublishError("publish failed")
    assert isinstance(err, EscaleError)


def test_config_error_is_escale_error():
    err = ConfigError("bad config")
    assert isinstance(err, EscaleError)


def test_media_error_is_escale_error():
    assert isinstance(MediaError("bad identifier"), EscaleError)
