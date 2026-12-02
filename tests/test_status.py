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


def test_only_created_departments_are_listed(asset):
    """A department of the project's plan shows once its folder exists
    (decided 2026-12-02): a new asset lists none."""
    plan = asset.project.config["departments"]["asset"]
    assert status.dept_statuses(asset) == {}
    assert status.existing_departments(asset) == []
    assert status.planned_departments(asset) == plan
    assert status.missing_departments(asset) == plan
    asset.create_department("rigging")
    asset.create_department("modeling")
    asset.create_department("groom")                    # not in the plan
    assert status.existing_departments(asset) == ["modeling", "rigging", "groom"]  # plan order first
    assert status.missing_departments(asset) == [d for d in plan
                                                 if d not in ("modeling", "rigging")]
    st = status.dept_statuses(asset)
    assert list(st) == ["modeling", "rigging", "groom"] and set(st.values()) == {"todo"}
    # an explicit list is still honoured (a caller asking about the whole plan)
    assert set(status.dept_statuses(asset, plan)) == set(plan)


def test_versions_make_wip(asset):
    asset.create_department("rigging")
    save_version(asset, "modeling", "main", ".hip")
    st = status.dept_statuses(asset)
    assert st["modeling"] == "wip"
    assert st["rigging"] == "todo"


def test_publish_makes_done(asset, tmp_path):
    save_version(asset, "modeling", "main", ".hip")
    src = tmp_path / "out.usd"
    src.write_text("usd")
    publish(asset, "usdModeling", [src], user="a.rourke")
    st = status.dept_statuses(asset)
    assert st["modeling"] == "done"


def test_sidecar_override_wins(asset):
    save_version(asset, "modeling", "main", ".hip")
    status.set_dept_status(asset, "modeling", "done")
    assert status.dept_statuses(asset)["modeling"] == "done"
    status.set_dept_status(asset, "modeling", None)
    assert status.dept_statuses(asset)["modeling"] == "wip"


def test_dept_overrides_lists_hand_set_statuses(asset):
    assert status.dept_overrides(asset) == {}
    status.set_dept_status(asset, "modeling", "done")
    status.set_dept_status(asset, "rigging", "retake")
    assert status.dept_overrides(asset) == {"modeling": "done", "rigging": "retake"}
    status.set_dept_status(asset, "modeling", None)
    assert status.dept_overrides(asset) == {"rigging": "retake"}


def test_every_protocol_status_can_be_forced(asset):
    asset.create_department("modeling")
    for st in status.STATUSES:
        status.set_dept_status(asset, "modeling", st)
        assert status.dept_statuses(asset)["modeling"] == st
        assert st in status.STATUS_LABELS and st in status.STATUS_MEANING


def test_legacy_empty_reads_as_todo(asset):
    from escale.core.config import Config
    asset.create_department("modeling")
    asset.create_department("rigging")
    Config.set_entity_metadata(asset.path, {"dept_status": {"modeling": "empty",
                                                            "rigging": "bogus"}})
    assert status.dept_statuses(asset)["modeling"] == "todo"
    assert status.dept_statuses(asset)["rigging"] == "todo"   # bogus ignored
    assert status.dept_overrides(asset) == {"modeling": "todo"}
    status.set_dept_status(asset, "fur", "empty")            # legacy spelling accepted
    assert status.dept_overrides(asset)["fur"] == "todo"


def test_task_inherits_department_status(asset):
    save_version(asset, "modeling", "main", ".hip")
    asset.create_task("modeling", "review")
    assert status.task_statuses(asset, "modeling") == {"main": "wip", "review": "wip"}
    status.set_dept_status(asset, "modeling", "retake")
    assert status.task_statuses(asset, "modeling") == {"main": "retake", "review": "retake"}


def test_task_override_only_changes_that_task(asset):
    save_version(asset, "modeling", "main", ".hip")
    asset.create_task("modeling", "review")
    status.set_task_status(asset, "modeling", "review", "done")
    assert status.task_statuses(asset, "modeling") == {"main": "wip", "review": "done"}
    assert status.dept_statuses(asset)["modeling"] == "wip"      # department untouched
    assert status.task_overrides(asset) == {"modeling": {"review": "done"}}
    assert status.task_overrides(asset, "modeling") == {"review": "done"}
    status.set_task_status(asset, "modeling", "review", None)
    assert status.task_statuses(asset, "modeling")["review"] == "wip"
    assert status.task_overrides(asset) == {}


def test_task_override_accepts_legacy_and_rejects_unknown(asset):
    asset.create_task("modeling", "main")
    status.set_task_status(asset, "modeling", "main", "empty")
    assert status.task_statuses(asset, "modeling")["main"] == "todo"
    with pytest.raises(ValueError):
        status.set_task_status(asset, "modeling", "main", "finished")


def test_set_invalid_status_raises(asset):
    with pytest.raises(ValueError):
        status.set_dept_status(asset, "modeling", "finished")


def test_completion_weights():
    c = status.completion({"a": "done", "b": "wip", "c": "todo", "d": "todo"})
    assert c == {"pct": 38, "done": 1, "active": 2, "total": 4}


def test_completion_protocol_statuses():
    c = status.completion({"a": "cbb", "b": "review", "c": "retake",
                           "d": "ready", "e": "omit"})
    # omit is dropped from the total; cbb counts as approved
    assert c["total"] == 4
    assert c["done"] == 1
    assert c["active"] == 3            # ready is not started
    assert c["pct"] == round((1 + 0.75 + 0.5 + 0) / 4 * 100)


def test_publish_records_user(asset, tmp_path):
    from escale.core.publish import list_publishes
    src = tmp_path / "out.usd"
    src.write_text("usd")
    publish(asset, "usdModeling", [src], comment="first", user="a.rourke")
    info = list_publishes(asset)[0]
    assert info.user == "a.rourke"
    assert info.comment == "first"
