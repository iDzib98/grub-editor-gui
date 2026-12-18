from pathlib import Path

from grub_editor_gui.core import theme_model


SAMPLE = """# comment
title-text: "My Theme"
desktop-image: "background.png"
desktop-color: "#000000"

+ boot_menu {
  left = 10%
  top = 20%
  width = 80%
  height = 50%
  item_color = "#cccccc"
  selected_item_color = "#ffffff"
}

+ label {
  text = "Hello"
}
"""


def test_parse_globals_and_components():
    globals_out, components, errors = theme_model.parse_theme_text(SAMPLE)
    assert not errors
    g = dict(globals_out)
    assert g["title-text"] == '"My Theme"'
    kinds = [c.kind for c in components]
    assert kinds == ["boot_menu", "label"]


def test_get_and_set_global():
    text = SAMPLE
    assert theme_model.get_global(text, "desktop-image") == "background.png"
    new = theme_model.set_global(text, "desktop-image", "bg.png")
    assert theme_model.get_global(new, "desktop-image") == "bg.png"
    # original key replaced once
    assert new.count("desktop-image") == 1


def test_get_and_set_component_property():
    text = SAMPLE
    assert theme_model.get_component_property(text, "boot_menu", "left") == "10%"
    new = theme_model.set_component_property(text, "boot_menu", "left", "15%")
    assert theme_model.get_component_property(new, "boot_menu", "left") == "15%"
    # other props remain
    assert theme_model.get_component_property(new, "boot_menu", "item_color") == "#cccccc"


def test_set_component_property_adds_component_when_missing():
    text = 'title-text: ""\n'
    new = theme_model.set_component_property(text, "boot_menu", "left", "10%")
    assert "+ boot_menu {" in new
    assert theme_model.get_component_property(new, "boot_menu", "left") == "10%"


def test_save_and_load_theme(tmp_path: Path):
    theme_dir = tmp_path / "mytheme"
    theme_dir.mkdir()
    p = theme_model.save_theme_text(theme_dir, SAMPLE)
    assert p.exists()
    model = theme_model.load_theme(theme_dir)
    assert model.theme_txt_path == p
    assert model.parse_errors == []
    assert theme_model.get_global(model.text, "desktop-color") == "#000000"


def test_basic_validate_detects_unbalanced_braces():
    bad = "+ boot_menu {\n  left = 10%\n"
    issues = theme_model.basic_validate(bad)
    assert any("Llaves desbalanceadas" in i for i in issues)


def test_basic_validate_warns_missing_boot_menu():
    issues = theme_model.basic_validate('title-text: "x"\n')
    assert any("boot_menu" in i for i in issues)
