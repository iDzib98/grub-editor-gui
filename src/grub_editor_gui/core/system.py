from __future__ import annotations

import os
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class SystemInfo:
    has_qemu: bool
    has_kvm: bool
    has_grub2_theme_preview: bool
    has_mtools: bool
    has_xorriso: bool
    update_grub_cmd: list[str] | None
    grub_mkconfig_cmd: list[str] | None
    has_pkexec: bool
    has_grub_mkfont: bool


def which(name: str) -> str | None:
    return shutil.which(name)


def detect_update_grub() -> list[str] | None:
    # Prefer update-grub wrapper when present (Debian/Ubuntu family).
    for name in ("update-grub", "update-grub2"):
        path = which(name)
        if path:
            return [path]
    # Fallback to grub-mkconfig with common output path.
    mkconfig = which("grub-mkconfig") or which("grub2-mkconfig")
    if mkconfig:
        output = "/boot/grub/grub.cfg"
        return [mkconfig, "-o", output]
    return None


def detect_grub_mkconfig() -> list[str] | None:
    for name in ("grub-mkconfig", "grub2-mkconfig"):
        path = which(name)
        if path:
            return [path]
    return None


def detect_system() -> SystemInfo:
    return SystemInfo(
        has_qemu=which("qemu-system-x86_64") is not None,
        has_kvm=os.path.exists("/dev/kvm"),
        has_grub2_theme_preview=which("grub2-theme-preview") is not None,
        has_mtools=which("mcopy") is not None,
        has_xorriso=which("xorriso") is not None,
        update_grub_cmd=detect_update_grub(),
        grub_mkconfig_cmd=detect_grub_mkconfig(),
        has_pkexec=which("pkexec") is not None,
        has_grub_mkfont=which("grub-mkfont") is not None,
    )


def preview_backend_command(theme_dir: str, resolution: str | None = None) -> list[str] | None:
    exe = which("grub2-theme-preview")
    if not exe:
        return None
    cmd = [exe, theme_dir]
    if resolution:
        cmd.extend(["--resolution", resolution])
    return cmd
