"""Resolve and draw GRUB theme 9-slice pixmap styles (e.g. boot_menu_*.png).

GRUB gfxmenu composes boxes from image pieces named <prefix><piece><suffix>
where piece is one of nw, n, ne, w, c, e, sw, s, se. Some themes only provide
a subset (for example slider_n.png / slider_c.png / slider_s.png).
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf  # noqa: E402

PIECES = ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")


@dataclass
class PixmapStyle:
    pieces: dict[str, Path]
    corner_w: int = 0
    corner_h: int = 0
    left_pad: int = 0
    top_pad: int = 0
    right_pad: int = 0
    bottom_pad: int = 0

    @property
    def found(self) -> bool:
        return bool(self.pieces)

    def has_full_nine(self) -> bool:
        return all(p in self.pieces for p in PIECES)


def _image_size(path: Path) -> tuple[int, int]:
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(str(path))
        return pix.get_width(), pix.get_height()
    except Exception:
        return 0, 0


def resolve_style(theme_dir: Path | None, pattern: str | None) -> PixmapStyle:
    """Find 9-slice files matching a GRUB pixmap style pattern."""
    if not theme_dir or not pattern:
        return PixmapStyle({})
    pat = pattern.strip().strip('"').strip("'")
    if not pat:
        return PixmapStyle({})

    # Determine prefix/suffix from wildcard pattern such as 'boot_menu_*.png'.
    if "*" in pat:
        idx = pat.index("*")
        prefix, suffix = pat[:idx], pat[idx + 1:]
    else:
        # Exact file or stem: treat stem as prefix with .png suffix.
        p = Path(pat)
        suffix = p.suffix or ".png"
        prefix = pat[: -len(suffix)] if pat.endswith(suffix) else pat
        if not prefix.endswith("_"):
            prefix += "_"

    root = Path(theme_dir)
    pieces: dict[str, Path] = {}
    for piece in PIECES:
        cand = root / f"{prefix}{piece}{suffix}"
        if cand.is_file():
            pieces[piece] = cand

    # Some themes provide only a single center image (e.g. 'slider_c.png')
    # or a plain filename from the property itself.
    if not pieces:
        exact = root / pat
        if exact.is_file():
            pieces["c"] = exact

    def width(key: str) -> int:
        return _image_size(pieces[key])[0] if key in pieces else 0

    def height(key: str) -> int:
        return _image_size(pieces[key])[1] if key in pieces else 0

    # Match grub-core/gfxmenu/widget-box.c: box padding is the maximum size
    # of each side and its adjacent corners.
    left = max(width("w"), width("nw"), width("sw"))
    right = max(width("e"), width("ne"), width("se"))
    top = max(height("n"), height("nw"), height("ne"))
    bottom = max(height("s"), height("sw"), height("se"))

    # The 3-piece vertical thumb uses n/c/s as fixed-height caps.
    if set(pieces) == {"n", "c", "s"}:
        top = height("n")
        bottom = height("s")

    return PixmapStyle(
        pieces=pieces,
        corner_w=max(left, right),
        corner_h=max(top, bottom),
        left_pad=left,
        top_pad=top,
        right_pad=right,
        bottom_pad=bottom,
    )


def load_style_from_files(theme_dir: Path | None, prefix: str, suffix: str = ".png") -> PixmapStyle:
    return resolve_style(theme_dir, f"{prefix}*{suffix}")


def _paint_piece(cr, path: Path, x: float, y: float, w: float, h: float, stretch_x: bool, stretch_y: bool) -> None:
    if w <= 0 or h <= 0:
        return
    try:
        if stretch_x or stretch_y:
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), max(1, int(round(w))), max(1, int(round(h))), False)
            Gdk.cairo_set_source_pixbuf(cr, pix, x, y)
            cr.paint()
        else:
            pix = GdkPixbuf.Pixbuf.new_from_file(str(path))
            pw, ph = pix.get_width(), pix.get_height()
            sx = min(1.0, w / max(1, pw))
            sy = min(1.0, h / max(1, ph))
            s = min(sx, sy)
            dw, dh = pw * s, ph * s
            if s < 1.0:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), max(1, int(round(dw))), max(1, int(round(dh))), True)
                dw, dh = pix.get_width(), pix.get_height()
            Gdk.cairo_set_source_pixbuf(cr, pix, x + (w - dw) / 2, y + (h - dh) / 2)
            cr.paint()
    except Exception:
        pass


def draw_style(
    cr,
    style: PixmapStyle,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill_color=(0, 0, 0, 0.35),
    border_color=(1, 1, 1, 0.25),
    radius: float = 8.0,
) -> bool:
    """Draw a pixmap style box. Returns True if any pixmap was painted."""
    if not style.found:
        _draw_rounded_fallback(cr, x, y, w, h, fill_color, border_color, radius)
        return False

    p = style.pieces
    if set(p) == {"c"}:
        _paint_piece(cr, p["c"], x, y, w, h, True, True)
        return True

    left = style.left_pad
    right = style.right_pad
    top = style.top_pad
    bottom = style.bottom_pad
    content_w = max(0, w - left - right)
    content_h = max(0, h - top - bottom)

    # Match GRUB's box widget: scale N/S to content width, E/W to content
    # height, and the center to the content dimensions. Corners are blitted
    # at their native pixel size (never squeezed to fit).
    if "c" in p:
        _paint_piece(cr, p["c"], x + left, y + top, content_w, content_h, True, True)
    if "n" in p:
        _paint_piece(cr, p["n"], x + left, y, content_w, _image_size(p["n"])[1], True, False)
    if "s" in p:
        sw, sh = _image_size(p["s"])
        _paint_piece(cr, p["s"], x + left, y + h - sh, content_w, sh, True, False)
    if "w" in p:
        ww, wh = _image_size(p["w"])
        _paint_piece(cr, p["w"], x, y + top, ww, content_h, False, True)
    if "e" in p:
        ew, eh = _image_size(p["e"])
        _paint_piece(cr, p["e"], x + w - ew, y + top, ew, content_h, False, True)

    for key in ("nw", "ne", "sw", "se"):
        if key not in p:
            continue
        pw, ph = _image_size(p[key])
        cx = x if key in ("nw", "sw") else x + w - pw
        cy = y if key in ("nw", "ne") else y + h - ph
        _paint_piece(cr, p[key], cx, cy, pw, ph, False, False)
    return True


def _draw_rounded_fallback(cr, x, y, w, h, fill_color, border_color, radius) -> None:
    if w <= 0 or h <= 0:
        return
    r = max(0.0, min(radius, w / 2, h / 2))
    if r > 0:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -1.57079632679, 0)
        cr.arc(x + w - r, y + h - r, r, 0, 1.57079632679)
        cr.arc(x + r, y + h - r, r, 1.57079632679, 3.14159265359)
        cr.arc(x + r, y + r, r, 3.14159265359, 4.71238898038)
        cr.close_path()
    else:
        cr.rectangle(x, y, w, h)
    cr.set_source_rgba(*fill_color)
    cr.fill_preserve()
    cr.set_source_rgba(*border_color)
    cr.set_line_width(1)
    cr.stroke()
