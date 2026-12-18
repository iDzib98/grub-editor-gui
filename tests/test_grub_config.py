from grub_editor_gui.core import grub_config


def test_get_and_set_value():
    content = """GRUB_DEFAULT=0
GRUB_TIMEOUT=5
#GRUB_THEME="/old"
"""
    assert grub_config.get_value(content, "GRUB_TIMEOUT") == "5"
    assert grub_config.get_value(content, "GRUB_THEME") is None

    new = grub_config.set_value(content, "GRUB_THEME", "/boot/grub/themes/x/theme.txt")
    assert 'GRUB_THEME="/boot/grub/themes/x/theme.txt"' in new
    # replaces/sets cleanly (only one active assignment)
    new2 = grub_config.set_value(new, "GRUB_THEME", "/boot/grub/themes/y/theme.txt")
    active = [l for l in new2.splitlines() if l.lstrip().startswith("GRUB_THEME=")]
    assert len(active) == 1
    assert "/boot/grub/themes/y/theme.txt" in new2


def test_ensure_grub_theme_appends_when_missing():
    content = "GRUB_DEFAULT=0\n"
    out = grub_config.ensure_grub_theme(content, "/boot/grub/themes/t/theme.txt")
    assert out.strip().endswith('GRUB_THEME="/boot/grub/themes/t/theme.txt"')
