"""Reader and bitmap renderer for GRUB PFF2 (.pf2) fonts.

The parser supports the uncompressed one-bit glyph format used by theme fonts.
Compressed character blocks are left to the existing Pango fallback.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cairo


@dataclass
class Glyph:
    codepoint: int
    width: int
    height: int
    x_offset: int
    y_offset: int
    advance: int
    bitmap: bytes
    _mask: cairo.ImageSurface | None = field(default=None, repr=False)
    _mask_data: bytearray | None = field(default=None, repr=False)

    def mask(self) -> cairo.ImageSurface | None:
        if self.width <= 0 or self.height <= 0:
            return None
        if self._mask is not None:
            return self._mask
        stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, self.width)
        data = bytearray(stride * self.height)
        for bit_index in range(self.width * self.height):
            if self.bitmap[bit_index // 8] & (0x80 >> (bit_index % 8)):
                y, x = divmod(bit_index, self.width)
                data[y * stride + x] = 255
        self._mask_data = data
        self._mask = cairo.ImageSurface.create_for_data(
            data, cairo.FORMAT_A8, self.width, self.height, stride
        )
        return self._mask


@dataclass
class Pf2Font:
    path: Path
    name: str
    family: str
    point_size: int
    ascent: int
    descent: int
    max_char_height: int
    weight: str
    glyph_index: dict[int, tuple[int, int]]
    data: bytes = field(repr=False)
    _glyphs: dict[int, Glyph | None] = field(default_factory=dict, repr=False)

    @property
    def line_height(self) -> int:
        # GRUB gfxmenu uses its default one-pixel leading.
        return self.ascent + self.descent + 1

    def glyph(self, codepoint: int) -> Glyph | None:
        if codepoint in self._glyphs:
            return self._glyphs[codepoint]
        item = self.glyph_index.get(codepoint)
        if item is None:
            self._glyphs[codepoint] = None
            return None
        flags, offset = item
        # PFF2 storage flags 0 means packed one-bit glyph data. Other encodings
        # (notably compressed blocks) are intentionally handled by Pango.
        if flags & 0x07:
            self._glyphs[codepoint] = None
            return None
        try:
            width, height, xoff, yoff, advance = struct.unpack_from(">HHhhh", self.data, offset)
            if width > 4096 or height > 4096:
                raise ValueError("unreasonable glyph dimensions")
            byte_count = (width * height + 7) // 8
            start = offset + 10
            bitmap = self.data[start : start + byte_count]
            if len(bitmap) != byte_count:
                raise ValueError("truncated glyph bitmap")
            result = Glyph(codepoint, width, height, xoff, yoff, advance, bitmap)
        except (ValueError, struct.error):
            result = None
        self._glyphs[codepoint] = result
        return result

    def text_width(self, text: str) -> int:
        width = 0
        for char in text:
            glyph = glyph_with_fallback(self, ord(char))
            width += glyph.advance if glyph else max(1, self.point_size // 2)
        return width

    def draw_text(self, cr, text: str, x: float, baseline: float, color) -> float:
        cursor = x
        for char in text:
            glyph = glyph_with_fallback(self, ord(char))
            if glyph is None:
                cursor += max(1, self.point_size // 2)
                continue
            mask = glyph.mask()
            if mask is not None:
                cr.set_source_rgba(*color)
                cr.mask_surface(
                    mask,
                    cursor + glyph.x_offset,
                    baseline - glyph.y_offset - glyph.height,
                )
            cursor += glyph.advance
        return cursor


def _read_font(path: Path) -> Pf2Font:
    blob = path.read_bytes()
    if len(blob) < 12:
        raise ValueError("not a PFF2 font")
    offset = 0
    sections: dict[bytes, bytes] = {}
    data_offset = None
    while offset + 8 <= len(blob):
        tag = blob[offset : offset + 4]
        length = struct.unpack_from(">I", blob, offset + 4)[0]
        start = offset + 8
        if tag == b"DATA":
            data_offset = start
            break
        end = start + length
        if end > len(blob):
            raise ValueError(f"truncated {tag!r} section")
        sections[tag] = blob[start:end]
        offset = end

    if sections.get(b"FILE") != b"PFF2" or data_offset is None:
        raise ValueError("invalid PFF2 section structure")
    chix = sections.get(b"CHIX", b"")
    if len(chix) % 9:
        raise ValueError("invalid PFF2 character index")

    glyph_index: dict[int, tuple[int, int]] = {}
    for pos in range(0, len(chix), 9):
        codepoint = struct.unpack_from(">I", chix, pos)[0]
        flags = chix[pos + 4]
        glyph_offset = struct.unpack_from(">I", chix, pos + 5)[0]
        if glyph_offset < data_offset or glyph_offset + 10 > len(blob):
            continue
        glyph_index[codepoint] = (flags, glyph_offset)

    def text(tag: bytes) -> str:
        return sections.get(tag, b"").rstrip(b"\0").decode("utf-8", "replace")

    def number(tag: bytes) -> int:
        raw = sections.get(tag, b"")
        return struct.unpack(">H", raw)[0] if len(raw) == 2 else 0

    return Pf2Font(
        path=path,
        name=text(b"NAME"),
        family=text(b"FAMI"),
        point_size=number(b"PTSZ"),
        ascent=number(b"ASCE"),
        descent=number(b"DESC"),
        max_char_height=number(b"MAXH"),
        weight=text(b"WEIG").casefold() or "normal",
        glyph_index=glyph_index,
        data=blob,
    )


@lru_cache(maxsize=256)
def _read_font_cached(path: str) -> Pf2Font | None:
    try:
        return _read_font(Path(path))
    except (OSError, ValueError, struct.error):
        return None


def load_theme_fonts(theme_dir: Path | None) -> tuple[Pf2Font, ...]:
    if not theme_dir:
        return ()
    root = Path(theme_dir)
    try:
        # grub2-theme-preview loads the root font files in case-insensitive
        # order, followed by files under f/. The last loaded font is GRUB's
        # fallback when a requested font name is absent.
        paths = []
        for folder in (root, root / "f"):
            paths.extend(sorted(
                (p.resolve() for p in folder.glob("*.pf2") if p.is_file()),
                key=lambda p: p.name.casefold(),
            ))
    except OSError:
        return ()
    return tuple(font for p in paths if (font := _read_font_cached(str(p))) is not None)


def find_font(theme_dir: Path | None, font_name: str | None) -> Pf2Font | None:
    """Find an exact PFF2 name, then the closest same-family size."""
    fonts = load_theme_fonts(theme_dir)
    if not fonts:
        return None
    requested = (font_name or "").strip().strip('"').strip("'")
    if not requested:
        return None
    key = requested.casefold()
    for font in fonts:
        if font.name.casefold() == key:
            return font

    # grub_font_get() returns the most recently loaded font when no exact
    # name exists. grub2-theme-preview loads theme fonts in this same order.
    return fonts[-1]


def glyph_with_fallback(font: Pf2Font, codepoint: int) -> Glyph | None:
    """Resolve missing glyphs using GRUB's metric-based font fallback."""
    glyph = font.glyph(codepoint)
    if glyph is not None:
        return glyph

    root = font.path.parent.parent if font.path.parent.name == "f" else font.path.parent
    best_glyph = None
    best_diversity = 1 << 30
    # GRUB registers newly loaded fonts at the head of its list, so reverse
    # load order also preserves its tie-breaking behavior.
    for candidate in reversed(load_theme_fonts(root)):
        if candidate is font:
            continue
        other = candidate.glyph(codepoint)
        if other is None:
            continue
        diversity = abs(candidate.ascent - font.ascent) * 8
        diversity += abs(candidate.max_char_height - font.max_char_height) * 8
        diversity += 5 if candidate.weight != font.weight else 0
        if diversity < best_diversity:
            best_glyph = other
            best_diversity = diversity
    return best_glyph
