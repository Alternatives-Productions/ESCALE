"""An asset's texture sets on the Export page: listed as the product
``textureSet`` from the textures folder (nothing copied), tagged PUBLISH
there, never published into.

Skipped without Qt.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import textures  # noqa: E402
from escale.core import user_settings as core_user  # noqa: E402
from escale.core.entity import Asset  # noqa: E402
from escale.core.exceptions import EscaleError  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.publish import (RESERVED_PRODUCTS, add_product_type, create_product,  # noqa: E402
                                 list_products, publish)
from escale.gui import theme, widgets  # noqa: E402

MAPS = ("ADP_char_hero_4K_DIFF_ACEScg.1001.tif", "ADP_char_hero_4K_NRM_raw.1001.exr")


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def win(app, tmp_path):
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    Asset.create(project, "prop", "gun")                       # an asset with no texture
    src = tmp_path / "hero.usd"
    src.write_text("x")
    publish(hero, "usdModeling", [src])
    for number in (1, 2, 3):
        folder = hero.textures_path() / f"v{number:04d}"
        folder.mkdir(parents=True)
        for name in MAPS:
            (folder / name).write_text("t")
    window = MainWindow(project, core_user.load())
    window.resize(1400, 900)
    window.show()
    _pump(app)
    return window


def _asset(win, name):
    return next(a for a in win.pvm.assets if a.entity.full_name.endswith(name))


def test_the_texture_sets_are_a_product_of_the_page(app, win):
    from escale.gui.export_page import VersionRow, vtext

    hero = _asset(win, "hero")
    assert [p.name for p in hero.products] == ["textureSet", "usdModeling"]
    sets = hero.products[0]
    assert sets.textures and sets.fmt == "tex" and sets.folder == hero.entity.textures_path()
    assert [vtext(v) for v in sets.versions] == ["v0001", "v0002", "v0003"]
    assert not hero.products[1].textures
    assert [p.name for p in _asset(win, "gun").products] == []       # no set, no line

    win.select_entity(hero)
    win.set_page("export")
    page = win.export_page
    page.open_group("textureSet")
    page._select(sets)
    _pump(app)
    heads = {h.property("product") for h in page.findChildren(widgets.GroupHeader)}
    assert heads == {None, "usdModeling"}            # a drop cannot target the sets' line
    rows = page.findChildren(VersionRow)
    assert len(rows) == 1 and rows[0].drag_paths == [str(sets.latest.path)]
    texts = [w.text() for w in page.findChildren(type(widgets.label("")))]
    assert "TEXTURE SETS" in texts and "v0003" in texts
    assert any("3 sets" in t and "textures folder" in t for t in texts)
    # the footer does not offer to publish into the sets
    from qtpy.QtWidgets import QPushButton

    buttons = [b.text() for b in page._footer.findChildren(QPushButton)]
    assert "Publish" in buttons and not any("textureSet" in b for b in buttons)


def test_set_as_publish_tags_the_set_in_its_folder(app, win):
    hero = _asset(win, "hero")
    win.select_entity(hero)
    win.set_page("export")
    sets = hero.products[0]
    second = sets.versions[1]
    export_before = list_products(hero.entity)

    win.set_published(sets, second, True)
    _pump(app)
    assert textures.published_name(hero.entity) == "v0002"
    assert list_products(hero.entity) == export_before           # nothing copied to export
    fresh = win.entity.products[0]
    assert [v.published for v in fresh.versions] == [False, True, False]
    assert win.export_page.sel_name == "textureSet" and win.export_page.sel_version == 2
    # the tagged set stays in view with the latest; the first one folds
    from escale.gui.export_page import VersionRow

    assert len(win.export_page.findChildren(VersionRow)) == 2
    win.set_published(fresh, fresh.versions[1], False)
    assert textures.published_name(hero.entity) == ""


def test_no_product_can_take_the_sets_name(win):
    hero = _asset(win, "hero").entity
    assert textures.PRODUCT in RESERVED_PRODUCTS
    with pytest.raises(EscaleError, match="texture sets"):
        create_product(hero, "textureSet")
    with pytest.raises(EscaleError, match="texture sets"):
        add_product_type(hero.project, "asset", "textureSet")
