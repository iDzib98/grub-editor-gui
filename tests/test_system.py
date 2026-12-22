from pathlib import Path

from grub_editor_gui.core import system


def test_detect_update_grub_outside_path(tmp_path: Path):
    executable = tmp_path / "update-grub"
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    executable.chmod(0o755)

    original_dirs = system.ADMIN_COMMAND_DIRS
    original_which = system.which
    system.ADMIN_COMMAND_DIRS = (str(tmp_path),)
    system.which = lambda _name: None
    try:
        assert system.detect_update_grub() == [str(executable)]
    finally:
        system.ADMIN_COMMAND_DIRS = original_dirs
        system.which = original_which


def test_detect_grub_mkconfig_outside_path(tmp_path: Path):
    executable = tmp_path / "grub-mkconfig"
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    executable.chmod(0o755)

    original_dirs = system.ADMIN_COMMAND_DIRS
    original_which = system.which
    system.ADMIN_COMMAND_DIRS = (str(tmp_path),)
    system.which = lambda _name: None
    try:
        assert system.detect_update_grub() == [
            str(executable),
            "-o",
            "/boot/grub/grub.cfg",
        ]
        assert system.detect_grub_mkconfig() == [str(executable)]
    finally:
        system.ADMIN_COMMAND_DIRS = original_dirs
        system.which = original_which
