"""Tests for department status derivation and completion."""

import pytest

from escale.core import status
from escale.core.entity import Asset
from escale.core.project import Project
from escale.core.publish import publish
from escale.core.versioning import save_version


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "spaceMarine")


def test_all_empty_by_default(asset):
    st = status.dept_statuses(asset)
    assert set(st.values()) == {"empty"}
    assert set(st) == set(asset.project.config["departments"]["asset"])


def test_versions_make_wip(asset):
    save_version(asset, "Modeling", "main", ".hip")
    st = status.dept_statuses(asset)
    assert st["Modeling"] == "wip"
    assert st["Rigging"] == "empty"


def test_publish_makes_done(asset, tmp_path):
    save_version(asset, "Modeling", "main", ".hip")
    src = tmp_path / "out.usd"
    src.write_text("usd")
    publish(asset, "usdModeling", [src], user="a.rourke")
    st = status.dept_statuses(asset)
    assert st["Modeling"] == "done"


def test_sidecar_override_wins(asset):
    save_version(asset, "Modeling", "main", ".hip")
    status.set_dept_status(asset, "Modeling", "done")
    assert status.dept_statuses(asset)["Modeling"] == "done"
    status.set_dept_status(asset, "Modeling", None)
    assert status.dept_statuses(asset)["Modeling"] == "wip"


def test_set_invalid_status_raises(asset):
    with pytest.raises(ValueError):
        status.set_dept_status(asset, "Modeling", "finished")


def test_completion_weights():
    c = status.completion({"a": "done", "b": "wip", "c": "empty", "d": "empty"})
    assert c == {"pct": 38, "done": 1, "active": 2, "total": 4}


def test_publish_records_user(asset, tmp_path):
    from escale.core.publish import list_publishes
    src = tmp_path / "out.usd"
    src.write_text("usd")
    publish(asset, "usdModeling", [src], comment="first", user="a.rourke")
    info = list_publishes(asset)[0]
    assert info.user == "a.rourke"
    assert info.comment == "first"
