import json
from pathlib import Path
from types import SimpleNamespace

from grub_editor_gui.core import privileged_helper


def test_apply_backs_up_cutefish_dropin_and_preserves_other_defaults(tmp_path: Path):
    source = tmp_path / "source-theme"
    source.mkdir()
    (source / "theme.txt").write_text('title-text: "My theme"\n', encoding="utf-8")
    (source / "background.png").write_bytes(b"background")

    default_grub = tmp_path / "default-grub"
    default_grub.write_text('GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\n', encoding="utf-8")
    defaults_d = tmp_path / "grub-defaults.d"
    defaults_d.mkdir()
    cutefish = defaults_d / privileged_helper.CUTEFISH_THEME_DROPIN
    cutefish.write_text(
        'GRUB_THEME=/usr/share/grub/themes/cutefish/theme.txt\n',
        encoding="utf-8",
    )
    unrelated = defaults_d / "custom-timeout.cfg"
    unrelated.write_text('GRUB_TIMEOUT_STYLE="menu"\n', encoding="utf-8")

    backup_dir = tmp_path / "backups"
    target_root = tmp_path / "boot/grub/themes"
    previous_defaults_dir = privileged_helper.DEFAULT_GRUB_D
    privileged_helper.DEFAULT_GRUB_D = defaults_d
    try:
        privileged_helper.apply(
            {
                "source_dir": str(source),
                "theme_name": "my-theme",
                "target_root": str(target_root),
                "default_grub": str(default_grub),
                "backup_dir": str(backup_dir),
                "run_update_grub": False,
            }
        )
    finally:
        privileged_helper.DEFAULT_GRUB_D = previous_defaults_dir

    assert not cutefish.exists()
    assert unrelated.read_text(encoding="utf-8") == 'GRUB_TIMEOUT_STYLE="menu"\n'
    assert (
        'GRUB_THEME="' + str(target_root / "my-theme/theme.txt") + '"'
        in default_grub.read_text(encoding="utf-8")
    )
    assert (target_root / "my-theme/background.png").read_bytes() == b"background"
    backups = list(backup_dir.glob("cutefish-plymouth-theme.cfg.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == (
        'GRUB_THEME=/usr/share/grub/themes/cutefish/theme.txt\n'
    )


def test_cutefish_dropin_is_preserved_if_it_sets_another_theme(tmp_path: Path):
    defaults_d = tmp_path / "grub-defaults.d"
    defaults_d.mkdir()
    dropin = defaults_d / privileged_helper.CUTEFISH_THEME_DROPIN
    dropin.write_text(
        'GRUB_THEME="/usr/share/grub/themes/other/theme.txt"\n',
        encoding="utf-8",
    )

    result = privileged_helper._backup_and_remove_cutefish_dropin(
        defaults_d, tmp_path / "backups"
    )

    assert result is None
    assert dropin.exists()
    assert not (tmp_path / "backups").exists()


def test_apply_plymouth_backs_up_config_installs_copy_and_rebuilds_initramfs(
    tmp_path: Path, monkeypatch
):
    themes_dir = tmp_path / "plymouth-themes"
    source = tmp_path / "custom-theme"
    source.mkdir()
    (source / "grub-editor-my-splash.plymouth").write_text(
        f"[Plymouth Theme]\nModuleName=script\n[script]\nImageDir={source}\n",
        encoding="utf-8",
    )
    (source / "grub-editor-my-splash.script").write_text('Image("logo.png");\n', encoding="utf-8")
    (source / "logo.png").write_bytes(b"logo")
    config = tmp_path / "plymouthd.conf"
    config.write_text("[Daemon]\nTheme=cutefish-logo\n", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    commands = []

    monkeypatch.setattr(privileged_helper, "PLYMOUTH_THEMES_DIR", themes_dir)
    monkeypatch.setattr(privileged_helper, "PLYMOUTH_CONFIG", config)
    monkeypatch.setattr(
        privileged_helper, "_detect_plymouth_set_default_theme", lambda: "/usr/sbin/plymouth-set-default-theme"
    )
    monkeypatch.setattr(
        privileged_helper.subprocess,
        "run",
        lambda cmd, **kwargs: (
            commands.append((cmd, kwargs)) or SimpleNamespace(returncode=0, stdout="", stderr="")
        ),
    )

    privileged_helper.apply_plymouth(
        {
            "theme_name": "grub-editor-my-splash",
            "source_dir": str(source),
            "backup_dir": str(backup_dir),
        }
    )

    installed = themes_dir / "grub-editor-my-splash"
    descriptor = (installed / "grub-editor-my-splash.plymouth").read_text(encoding="utf-8")
    assert f"ImageDir={installed}" in descriptor
    assert str(source) not in descriptor
    assert commands[0][0] == [
        "/usr/sbin/plymouth-set-default-theme",
        "grub-editor-my-splash",
        "--rebuild-initrd",
    ]
    assert len(list(backup_dir.glob("plymouthd.conf.bak.*"))) == 1


def test_apply_plymouth_rejects_invalid_theme_name_before_touching_config(
    tmp_path: Path, monkeypatch
):
    config = tmp_path / "plymouthd.conf"
    config.write_text("[Daemon]\nTheme=joy\n", encoding="utf-8")
    monkeypatch.setattr(privileged_helper, "PLYMOUTH_CONFIG", config)

    try:
        privileged_helper.apply_plymouth(
            {"theme_name": "../other", "backup_dir": str(tmp_path / "backups")}
        )
    except ValueError as exc:
        assert "inválido" in str(exc)
    else:
        raise AssertionError("El nombre con ruta debía rechazarse")

    assert not (tmp_path / "backups").exists()


def test_apply_plymouth_does_not_replace_an_existing_non_custom_theme(
    tmp_path: Path, monkeypatch
):
    themes_dir = tmp_path / "themes"
    existing = themes_dir / "grub-editor-theme"
    existing.mkdir(parents=True)
    (existing / "grub-editor-theme.plymouth").write_text(
        "[Plymouth Theme]\nDescription=Installed by a package\n",
        encoding="utf-8",
    )
    source = tmp_path / "source"
    source.mkdir()
    (source / "grub-editor-theme.plymouth").write_text(
        "[Plymouth Theme]\n", encoding="utf-8"
    )
    (source / "grub-editor-theme.script").write_text("", encoding="utf-8")
    config = tmp_path / "plymouthd.conf"
    config.write_text("[Daemon]\nTheme=joy\n", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(privileged_helper, "PLYMOUTH_THEMES_DIR", themes_dir)
    monkeypatch.setattr(privileged_helper, "PLYMOUTH_CONFIG", config)

    try:
        privileged_helper.apply_plymouth(
            {
                "theme_name": "grub-editor-theme",
                "source_dir": str(source),
                "backup_dir": str(backup_dir),
            }
        )
    except RuntimeError as exc:
        assert "Se rechazó reemplazar" in str(exc)
    else:
        raise AssertionError("El tema instalado debía conservarse")

    assert "Installed by a package" in (
        existing / "grub-editor-theme.plymouth"
    ).read_text(encoding="utf-8")
    assert not backup_dir.exists()


def test_apply_entries_keeps_grub_header_and_theme_generators_executable(
    tmp_path: Path,
):
    grub_d = tmp_path / "grub.d"
    grub_d.mkdir()
    generators = {}
    for name in ("00_header", "05_debian_theme", "10_linux", "30_os-prober"):
        generator = grub_d / name
        generator.write_text("#!/bin/sh\n", encoding="utf-8")
        generator.chmod(0o755)
        generators[name] = generator
    default_grub = tmp_path / "default-grub"
    default_grub.write_text('GRUB_THEME="/boot/grub/themes/test/theme.txt"\n')

    privileged_helper.apply_entries(
        {
            "entries": [
                {
                    "title": "Test Debian",
                    "type": "menuentry",
                    "classes": [],
                    "entry_id": "",
                    "body": "echo test",
                    "children": [],
                    "source": "",
                }
            ],
            "grub_d": str(grub_d),
            "custom_script": str(grub_d / "45_grub_editor_gui"),
            "state_dir": str(tmp_path / "state"),
            "default_grub": str(default_grub),
            "backup_dir": str(tmp_path / "backups"),
            "run_update_grub": False,
        }
    )

    assert generators["00_header"].stat().st_mode & 0o111
    assert generators["05_debian_theme"].stat().st_mode & 0o111
    assert not (generators["10_linux"].stat().st_mode & 0o111)
    assert not (generators["30_os-prober"].stat().st_mode & 0o111)
    disabled = json.loads(
        (tmp_path / "state" / "disabled_modes.json").read_text(encoding="utf-8")
    )
    assert "00_header" not in disabled
    assert "05_debian_theme" not in disabled
    assert disabled["10_linux"] == 0o755
    assert disabled["30_os-prober"] == 0o755


def test_apply_entries_repairs_bootstrap_generators_disabled_by_older_version(
    tmp_path: Path,
):
    grub_d = tmp_path / "grub.d"
    grub_d.mkdir()
    generators = {}
    for name in ("00_header", "05_debian_theme", "10_linux"):
        generator = grub_d / name
        generator.write_text("#!/bin/sh\n", encoding="utf-8")
        generator.chmod(0o644)
        generators[name] = generator
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "disabled_modes.json").write_text(
        json.dumps({"00_header": 0o755, "05_debian_theme": 0o755, "10_linux": 0o755}),
        encoding="utf-8",
    )
    default_grub = tmp_path / "default-grub"
    default_grub.write_text('GRUB_THEME="/boot/grub/themes/test/theme.txt"\n')

    privileged_helper.apply_entries(
        {
            "entries": [
                {
                    "title": "Test Debian",
                    "type": "menuentry",
                    "classes": [],
                    "entry_id": "",
                    "body": "echo test",
                    "children": [],
                    "source": "",
                }
            ],
            "grub_d": str(grub_d),
            "custom_script": str(grub_d / "45_grub_editor_gui"),
            "state_dir": str(state_dir),
            "default_grub": str(default_grub),
            "backup_dir": str(tmp_path / "backups"),
            "run_update_grub": False,
        }
    )

    assert generators["00_header"].stat().st_mode & 0o111
    assert generators["05_debian_theme"].stat().st_mode & 0o111
    assert not (generators["10_linux"].stat().st_mode & 0o111)
