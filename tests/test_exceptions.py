"""Tests for custom exception classes."""

from escale.core.exceptions import (
    OpenPipelineError,
    NamingError,
    VersionError,
    ProjectNotFoundError,
    EntityExistsError,
    PublishError,
    ConfigError,
)


def test_naming_error_is_openpipeline_error():
    err = NamingError("bad name")
    assert isinstance(err, OpenPipelineError)
    assert str(err) == "bad name"


def test_version_error_is_openpipeline_error():
    err = VersionError("no versions")
    assert isinstance(err, OpenPipelineError)
    assert str(err) == "no versions"


def test_project_not_found_error_is_openpipeline_error():
    err = ProjectNotFoundError("/fake/path")
    assert isinstance(err, OpenPipelineError)
    assert str(err) == "/fake/path"


def test_entity_exists_error_is_openpipeline_error():
    err = EntityExistsError("already exists")
    assert isinstance(err, OpenPipelineError)


def test_publish_error_is_openpipeline_error():
    err = PublishError("publish failed")
    assert isinstance(err, OpenPipelineError)


def test_config_error_is_openpipeline_error():
    err = ConfigError("bad config")
    assert isinstance(err, OpenPipelineError)
