from pathlib import Path

from grub_editor_gui.core import plymouth


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _write_png(path: Path, payload: bytes = b"image") -> None:
    path.write_bytes(PNG_SIGNATURE + payload)


def test_list_themes_reads_descriptors_and_preview_assets(tmp_path: Path):
    theme_dir = tmp_path / "example"
    theme_dir.mkdir()
    (theme_dir / "example.plymouth").write_text(
        "[Plymouth Theme]\nName=Example Theme\nDescription=Example splash\n"
        "ModuleName=script\n\n[script]\n"
        f"ImageDir={theme_dir}\n",
        encoding="utf-8",
    )
    _write_png(theme_dir / "background.png")
    _write_png(theme_dir / "logo.png")

    themes = plymouth.list_themes(tmp_path)

    assert len(themes) == 1
    assert themes[0].name == "example"
    assert themes[0].title == "Example Theme"
    assert themes[0].description == "Example splash"
    assert themes[0].preview_background == theme_dir / "background.png"
    assert themes[0].preview_logo == theme_dir / "logo.png"


def test_create_custom_theme_copies_joy_without_changing_original(tmp_path: Path):
    themes_dir = tmp_path / "themes"
    joy = themes_dir / "joy"
    joy.mkdir(parents=True)
    (joy / "joy.plymouth").write_text("[Plymouth Theme]\n", encoding="utf-8")
    (joy / "joy.script").write_text('bg = Image("background.png");\n', encoding="utf-8")
    _write_png(joy / "background.png", b"original-background")
    _write_png(joy / "debian_logo.png", b"original-logo")
    _write_png(joy / "debian_logo16.png", b"original-logo-small")
    background = tmp_path / "my-background.png"
    logo = tmp_path / "my-logo.png"
    _write_png(background, b"new-background")
    _write_png(logo, b"new-logo")

    destination = plymouth.create_custom_theme(
        "my-splash",
        background,
        logo,
        themes_dir=themes_dir,
        destination_base=tmp_path / "user-themes",
    )

    assert (destination / "background.png").read_bytes() == PNG_SIGNATURE + b"new-background"
    assert (destination / "debian_logo.png").read_bytes() == PNG_SIGNATURE + b"new-logo"
    assert (destination / "debian_logo16.png").read_bytes() == PNG_SIGNATURE + b"new-logo"
    assert destination.name == "grub-editor-my-splash"
    assert (destination / "grub-editor-my-splash.script").is_file()
    descriptor = (destination / "grub-editor-my-splash.plymouth").read_text(encoding="utf-8")
    assert f"ImageDir={destination}" in descriptor
    assert (joy / "background.png").read_bytes() == PNG_SIGNATURE + b"original-background"
    assert (joy / "debian_logo.png").read_bytes() == PNG_SIGNATURE + b"original-logo"
