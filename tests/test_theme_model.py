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

def test_list_and_edit_components_by_abs_index():
    text = """desktop-image: \"bg.png\"\n\n+ label {\n    text = \"Hola\"\n    color = \"#fff\"\n}\n\n+ image {\n    file = \"logo.png\"\n    top = 10%\n}\n"""
    refs = theme_model.list_components(text)
    assert len(refs) == 2
    assert refs[0].kind == "label"
    assert refs[1].kind == "image"

    new = theme_model.set_component_property_by_abs(text, 1, "file", "logo2.png")
    ref = theme_model.get_component_by_abs_index(new, 1)
    props = dict((k, theme_model._strip_quotes(v)) for k, v in ref.properties)
    assert props["file"] == "logo2.png"

    new2 = theme_model.insert_component(new, "progress_bar", after_abs_index=0)
    refs2 = theme_model.list_components(new2)
    assert [r.kind for r in refs2] == ["label", "progress_bar", "image"]

    new3 = theme_model.delete_component_by_abs_index(new2, 0)
    refs3 = theme_model.list_components(new3)
    assert [r.kind for r in refs3] == ["progress_bar", "image"]


def test_format_value_quotes_grub_strings():
    # GRUB gfxmenu requires quoted string literals; bare values are only
    # numbers, geometry expressions and booleans.
    assert theme_model._format_value("background.png") == '"background.png"'
    assert theme_model._format_value("center") == '"center"'
    assert theme_model._format_value("#eff0f1") == '"#eff0f1"'
    assert theme_model._format_value("@TIMEOUT_NOTIFICATION_LONG@") == '"@TIMEOUT_NOTIFICATION_LONG@"'
    assert theme_model._format_value("*") == '"*"'
    assert theme_model._format_value("") == '""'
    assert theme_model._format_value("50%-200") == "50%-200"
    assert theme_model._format_value("100%-87") == "100%-87"
    assert theme_model._format_value("20%") == "20%"
    assert theme_model._format_value("400") == "400"
    assert theme_model._format_value("true") == "true"
    assert theme_model._format_value("false") == "false"


def test_roundtrip_theme_preserves_quotes():
    text = (
        'desktop-image: "background.png"\n'
        'terminal-box: "terminal_*.png"\n'
        'title-text: ""\n'
        '\n'
        '+ progress_bar {\n'
        '    id = "__timeout__"\n'
        '    text = "@TIMEOUT_NOTIFICATION_LONG@"\n'
        '    bar_style = "*"\n'
        '    left = 50%-300\n'
        '    top = 95%-30\n'
        '    visible = false\n'
        '}\n'
    )
    out = text
    for k, v in theme_model.list_global_keys(text):
        out = theme_model.set_global(out, k, v)
    for ref in theme_model.list_components(out):
        for k, v in theme_model.get_component_prop_map(ref).items():
            out = theme_model.set_component_property_by_abs(out, ref.abs_index, k, v)
    assert out == text
