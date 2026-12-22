from pathlib import Path

from grub_editor_gui.core.installer_service import stage_theme_source


def test_stage_theme_source_keeps_original_and_uses_editor_text(tmp_path: Path):
    source = tmp_path / "readonly-theme"
    source.mkdir()
    original_text = 'title-text: "Original"\n'
    (source / "theme.txt").write_text(original_text, encoding="utf-8")
    (source / "background.png").write_bytes(b"theme asset")

    temporary, staged = stage_theme_source(
        source, 'title-text: "Edited in the GUI"'
    )
    try:
        assert staged != source
        assert (staged / "theme.txt").read_text(encoding="utf-8") == (
            'title-text: "Edited in the GUI"\n'
        )
        assert (staged / "background.png").read_bytes() == b"theme asset"
        assert (source / "theme.txt").read_text(encoding="utf-8") == original_text
    finally:
        temporary.cleanup()

    assert not staged.exists()
