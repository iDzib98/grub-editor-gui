"""Manage GRUB theme menu icons (PNG, with SVG/raster conversion via GdkPixbuf).

GRUB gfxmenu resolves a menuentry's icon as icons/<class>.png (or
icons/<class>.<suffix>.png), with icons/unknown.png as fallback.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

_CLASS_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
DEFAULT_ICON_SIZE = 32


@dataclass(frozen=True)
class IconInfo:
    name: str
    path: Path
    relative: str
    width: int
    height: int


def icons_dir(theme_dir: Path) -> Path:
    return Path(theme_dir) / "icons"


def sanitize_class(name: str) -> str:
    cleaned = name.strip().lower()
    cleaned = re.sub(r"\.png$", "", cleaned)
    if not cleaned or not _CLASS_RE.match(cleaned) or cleaned in {".", ".."}:
        raise ValueError(f"Nombre de clase/icono inválido: {name!r} (usa letras, números, _, ., -)")
    return cleaned


def list_icons(theme_dir: Path) -> list[IconInfo]:
    root = icons_dir(theme_dir)
    if not root.is_dir():
        return []
    out: list[IconInfo] = []
    for p in sorted(root.glob("*.png")):
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file(str(p))
            w, h = pix.get_width(), pix.get_height()
        except Exception:
            w = h = 0
        out.append(IconInfo(name=p.stem, path=p, relative=f"icons/{p.name}", width=w, height=h))
    return out


def icon_for_class(theme_dir: Path, cls: str, entry_id: str = "") -> Path | None:
    root = icons_dir(theme_dir)
    for key in (cls, entry_id):
        if not key:
            continue
        exact = root / f"{key}.png"
        if exact.is_file():
            return exact
        for p in sorted(root.glob(f"{key}.*.png")):
            return p
    fallback = root / "unknown.png"
    return fallback if fallback.is_file() else None


def _convert_to_png(source: Path, dest: Path, size: int) -> None:
    """Convert an image (PNG/SVG/JPEG/...) to a square-ish PNG preserving alpha."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = max(8, min(size, 512))

    # GdkPixbuf handles PNG/JPEG/GIF/BMP and SVG (via librsvg2-common loader).
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(source), size, size, True)
        pix.savev(str(dest), "png", [], [])
        return
    except Exception:
        pass

    # Fallback: rsvg-convert for SVG, ImageMagick for other formats.
    if source.suffix.lower() == ".svg" and shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-o", str(dest), str(source)], check=True)
        return
    converter = shutil.which("convert") or shutil.which("magick")
    if converter:
        subprocess.run([converter, str(source), "-background", "none", "-resize", f"{size}x{size}", str(dest)], check=True)
        return
    raise ValueError(
        f"No se pudo convertir '{source.name}' a PNG. "
        "Instala 'librsvg2-common' (SVG) o 'imagemagick' para otros formatos."
    )


def add_icon(
    theme_dir: Path,
    source: str | Path,
    class_name: str,
    size: int = DEFAULT_ICON_SIZE,
    overwrite: bool = False,
) -> Path:
    src = Path(source).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de icono: {src}")
    cls = sanitize_class(class_name)
    dest = icons_dir(theme_dir) / f"{cls}.png"
    if dest.exists() and not overwrite:
        raise FileExistsError(f"Ya existe el icono '{dest.name}'. Activa 'Sobrescribir' para reemplazarlo.")
    _convert_to_png(src, dest, size)
    return dest


def rename_icon(theme_dir: Path, old_name: str, new_class: str) -> Path:
    root = icons_dir(theme_dir)
    old = root / f"{sanitize_class(old_name)}.png"
    if not old.is_file():
        raise FileNotFoundError(f"No se encontró el icono: {old}")
    new = root / f"{sanitize_class(new_class)}.png"
    if new == old:
        return old
    if new.exists():
        raise FileExistsError(f"Ya existe el icono '{new.name}'.")
    old.rename(new)
    return new


def delete_icon(theme_dir: Path, name: str) -> None:
    p = icons_dir(theme_dir) / f"{sanitize_class(name)}.png"
    if not p.is_file():
        raise FileNotFoundError(f"No se encontró el icono: {p}")
    p.unlink()


def set_default_icon(theme_dir: Path, source: str | Path, size: int = DEFAULT_ICON_SIZE) -> Path:
    """Copy an existing PNG from the theme's icons/ folder to unknown.png."""
    src = Path(source)
    if not src.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de icono: {src}")
    dest = icons_dir(theme_dir) / "unknown.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest
