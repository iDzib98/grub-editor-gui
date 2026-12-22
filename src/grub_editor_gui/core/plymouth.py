from __future__ import annotations

import configparser
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

THEMES_DIR = Path("/usr/share/plymouth/themes")
PLYMOUTH_CONFIG = Path("/etc/plymouth/plymouthd.conf")
CUSTOM_THEME_BASE = Path(
    os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
) / "grub-editor-gui" / "plymouth"
THEME_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class PlymouthTheme:
    name: str
    title: str
    description: str
    directory: Path
    preview_background: Path | None = None
    preview_logo: Path | None = None


def _read_descriptor(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding="utf-8")
    return parser


def _theme_preview_assets(directory: Path, descriptor: Path) -> tuple[Path | None, Path | None]:
    parser = _read_descriptor(descriptor)
    section = "script"
    if not parser.has_section(section):
        section = "two-step"
    image_dir = Path(parser.get(section, "ImageDir", fallback=str(directory)))
    if not image_dir.is_absolute():
        image_dir = directory / image_dir
    if not image_dir.is_dir():
        image_dir = directory

    images = sorted(
        p for p in image_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )
    background = next(
        (p for p in images if any(word in p.stem.casefold() for word in ("background", "wallpaper", "bg"))),
        None,
    )
    if background is None and images:
        background = images[0]
    logo = next(
        (
            p for p in images
            if p != background
            and any(word in p.stem.casefold() for word in ("logo", "debian"))
        ),
        None,
    )
    if logo is None:
        logo = next((p for p in images if p != background), None)
    return background, logo


def list_themes(themes_dir: Path = THEMES_DIR) -> list[PlymouthTheme]:
    themes: list[PlymouthTheme] = []
    if not themes_dir.is_dir():
        return themes
    for directory in sorted(themes_dir.iterdir(), key=lambda p: p.name.casefold()):
        if not directory.is_dir():
            continue
        descriptors = sorted(directory.glob("*.plymouth"))
        if not descriptors:
            continue
        descriptor = descriptors[0]
        parser = _read_descriptor(descriptor)
        title = parser.get("Plymouth Theme", "Name", fallback=directory.name)
        description = parser.get("Plymouth Theme", "Description", fallback="")
        background, logo = _theme_preview_assets(directory, descriptor)
        themes.append(
            PlymouthTheme(
                name=directory.name,
                title=title,
                description=description,
                directory=directory,
                preview_background=background,
                preview_logo=logo,
            )
        )
    return themes


def get_current_theme(config_file: Path = PLYMOUTH_CONFIG) -> str | None:
    if not config_file.is_file():
        return None
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(config_file, encoding="utf-8")
        return parser.get("Daemon", "Theme", fallback=None)
    except (configparser.Error, OSError):
        return None


def create_custom_theme(
    name: str,
    background_png: str | Path,
    logo_png: str | Path,
    *,
    themes_dir: Path = THEMES_DIR,
    destination_base: Path = CUSTOM_THEME_BASE,
) -> Path:
    """Create a user-owned Joy-based theme with custom background and logo PNGs."""
    name = name.strip()
    if not THEME_NAME_RE.fullmatch(name):
        raise ValueError("El nombre debe contener solo letras, números, '.', '_' o '-'.")
    if not name.startswith("grub-editor-"):
        name = f"grub-editor-{name}"
    if not THEME_NAME_RE.fullmatch(name):
        raise ValueError("El nombre resultante del tema no es válido.")
    source = themes_dir / "joy"
    if not (source / "joy.plymouth").is_file() or not (source / "joy.script").is_file():
        raise FileNotFoundError("Se necesita el tema Plymouth 'joy' para crear una copia personalizable.")

    background = Path(background_png).expanduser().resolve()
    logo = Path(logo_png).expanduser().resolve()
    for image in (background, logo):
        if not image.is_file() or image.suffix.lower() != ".png":
            raise ValueError(f"El archivo debe ser una imagen PNG: {image}")
        with image.open("rb") as stream:
            signature = stream.read(8)
        if signature != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"El archivo no contiene una imagen PNG válida: {image}")

    destination_base.mkdir(parents=True, exist_ok=True)
    destination = destination_base / name
    if (themes_dir / name).exists():
        raise FileExistsError(f"El nombre ya pertenece a un tema instalado: {themes_dir / name}")
    if destination.exists():
        raise FileExistsError(f"Ya existe una copia personalizada: {destination}")

    try:
        shutil.copytree(source, destination)
        shutil.copy2(background, destination / "background.png")
        shutil.copy2(logo, destination / "debian_logo.png")
        shutil.copy2(logo, destination / "debian_logo16.png")
        (destination / "joy.plymouth").unlink()
        (destination / "joy.script").replace(destination / f"{name}.script")
        (destination / f"{name}.plymouth").write_text(
            "[Plymouth Theme]\n"
            f"Name=Personalizado: {name}\n"
            "Description=Tema creado con GRUB Theme Editor\n"
            "ModuleName=script\n\n"
            "[script]\n"
            f"ImageDir={destination}\n"
            f"ScriptFile={destination / (name + '.script')}\n",
            encoding="utf-8",
        )
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return destination
