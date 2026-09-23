"""Tests for the Protocol reference notes (escale.core.protocol)."""

import pytest

from escale.core import protocol, user_settings


def test_builtin_notes_ship_and_are_ordered():
    top = protocol.tree(protocol.builtin_dir())
    titles = [n.title for n in top]
    assert titles[:2] == ["Naming convention", "Statuses"]
    naming = top[0]
    assert naming.is_dir
    assert [c.title for c in naming.children][:3] == ["General rules", "Assets", "Shots"]
    assert all(not c.is_dir for c in naming.children)
    # every note reads and starts with a heading
    for note in protocol.notes(protocol.builtin_dir()):
        text = protocol.read(note.path, protocol.builtin_dir())
        assert text.lstrip().startswith("# "), note.path


def test_readme_is_not_a_note():
    titles = [n.title.lower() for n in protocol.tree(protocol.builtin_dir())]
    assert "readme" not in titles


def test_split_title():
    assert protocol.split_title("2 Assets") == (2, "Assets")
    assert protocol.split_title("10. Renders") == (10, "Renders")
    assert protocol.split_title("3_Folder hierarchy") == (3, "Folder hierarchy")
    assert protocol.split_title("Task statuses") == (10**6, "Task statuses")


def test_tree_skips_hidden_empty_and_non_markdown(tmp_path):
    (tmp_path / "2 B").mkdir()
    (tmp_path / "2 B" / "note.md").write_text("# b")
    (tmp_path / "1 A").mkdir()
    (tmp_path / "1 A" / "z.md").write_text("# z")
    (tmp_path / "1 A" / "a.md").write_text("# a")
    (tmp_path / "1 A" / "image.png").write_bytes(b"")
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "x.md").write_text("no")
    (tmp_path / "empty").mkdir()
    (tmp_path / "_drafts").mkdir()
    (tmp_path / "_drafts" / "d.md").write_text("no")
    (tmp_path / "loose.md").write_text("# loose")
    top = protocol.tree(tmp_path)
    assert [n.title for n in top] == ["A", "B", "loose"]
    assert [c.title for c in top[0].children] == ["a", "z"]


def test_read_strips_frontmatter_and_wikilinks(tmp_path):
    note = tmp_path / "n.md"
    note.write_text("---\ntags: [x]\nStatus: WIP\n---\n# Title\n\nSee [[Other note]] and "
                    "[[Some page|this]] and [[Page#Section|that]].\n", encoding="utf-8")
    text = protocol.read(note, tmp_path)
    assert text.startswith("# Title")
    assert "See Other note and this and that." in text


def test_read_refuses_outside_folder(tmp_path):
    inside = tmp_path / "docs"
    inside.mkdir()
    (tmp_path / "secret.md").write_text("# no")
    with pytest.raises(ValueError):
        protocol.read(tmp_path / "secret.md", inside)


def test_root_prefers_existing_user_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "settings.yaml"))
    settings = user_settings.defaults()
    assert protocol.root(settings) == (protocol.builtin_dir(), True)
    settings["preferences"][protocol.PREF_KEY] = str(tmp_path / "missing")
    assert protocol.root(settings) == (protocol.builtin_dir(), True)
    (tmp_path / "vault").mkdir()
    settings["preferences"][protocol.PREF_KEY] = str(tmp_path / "vault")
    assert protocol.root(settings) == (tmp_path / "vault", False)
