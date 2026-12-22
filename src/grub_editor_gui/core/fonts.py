"""Map GRUB gfxmenu font names to Pango font descriptions (pixel sizes).

GRUB loads .pf2 bitmap fonts by name (e.g. "DejaVu Sans Regular 16") and draws
at the fixed pixel size embedded in the .pf2 file. Pango cannot load .pf2, so
we resolve the closest installed family via fontconfig and apply an absolute
pixel size, which keeps line metrics much closer to GRUB than point sizes.
"""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path

import gi

gi.require_version("Pango", "1.0")
from gi.repository import Pango  # noqa: E402

_STYLE_WORDS = {"regular", "normal", "book", "bold", "medium", "semibold", "italic", "oblique", "light", "thin", "mono"}
_SIZE_RE = re.compile(r"\s(\d{1,3})\s*$")


@lru_cache(maxsize=128)
def _fc_match(query: str) -> str:
    try:
        out = subprocess.check_output(
            ["fc-match", "-f", "%{family}", query],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()
        return out.split(",")[0].strip()
    except Exception:
        return ""


def _family_for(query: str) -> str:
    q = query.strip().strip('"').strip("'")
    low = q.lower()
    if "terminus" in low:
        matched = _fc_match("Terminus")
        if "terminus" in matched.lower():
            return matched
        mono = _fc_match("monospace")
        return mono or "DejaVu Sans Mono"
    if "dejavu" in low:
        return "DejaVu Sans"
    if "liberation" in low:
        return "Liberation Sans"
    matched = _fc_match(q) if q else ""
    return matched or "Sans"


def _size_from_pf2(theme_dir: Path | None, grub_font: str) -> int | None:
    """Derive a pixel size from .pf2 filenames in the theme directory."""
    if not theme_dir:
        return None
    low = grub_font.strip().strip('"').strip("'").lower()
    try:
        files = list(Path(theme_dir).glob("*.pf2")) + list(Path(theme_dir).glob("**/*.pf2"))
    except Exception:
        return None
    best: int | None = None
    for f in files:
        name = f.name.lower()
        m = re.search(r"(\d{1,3})\.pf2$", name)
        if not m:
            continue
        size = int(m.group(1))
        if "terminus" in low and "terminus" in name:
            best = size if best is None or size > best else best
        elif "dejavu" in low and "dejavu" in name:
            if ("regular" in low and "regular" in name) or (best is None):
                best = size
    return best


def parse_grub_font(grub_font: str | None, theme_dir: Path | None = None, default_px: int = 16) -> tuple[str, int, Pango.Weight, Pango.Style]:
    """Return (pango_family, px_size, weight, slant) for a GRUB font name."""
    raw = (grub_font or "").strip().strip('"').strip("'")
    if not raw:
        return ("Sans", default_px, Pango.Weight.NORMAL, Pango.Style.NORMAL)

    m = _SIZE_RE.search(raw)
    size_px = int(m.group(1)) if m else None
    family_query = _SIZE_RE.sub("", raw).strip()
    if size_px is None:
        size_px = _size_from_pf2(theme_dir, raw) or default_px

    weight = Pango.Weight.BOLD if "bold" in family_query.lower() else Pango.Weight.NORMAL
    slant = Pango.Style.ITALIC if ("italic" in family_query.lower() or "oblique" in family_query.lower()) else Pango.Style.NORMAL
    family = _family_for(family_query)
    return (family, max(6, min(size_px, 200)), weight, slant)


def apply_font(layout, grub_font: str | None, theme_dir: Path | None = None, default_px: int = 16) -> None:
    """Apply a GRUB font to a PangoLayout using absolute pixel size."""
    family, px, weight, slant = parse_grub_font(grub_font, theme_dir, default_px)
    desc = Pango.FontDescription()
    desc.set_family(family)
    desc.set_absolute_size(px * Pango.SCALE)
    desc.set_weight(weight)
    desc.set_style(slant)
    layout.set_font_description(desc)
