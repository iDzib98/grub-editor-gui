from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Pango, PangoCairo  # noqa: E402

from ..core import theme_model
from ..core.fonts import apply_font
from ..core.layout import resolve_rect, Rect
from ..core.pf2_font import find_font
from ..core.pixmap_style import draw_style, resolve_style


def _parse_color(value: str | None, fallback=(1, 1, 1, 1)):
    if not value:
        return fallback
    s = value.strip().strip('"').strip("'")
    rgba = Gdk.RGBA()
    if s.startswith("#"):
        hexpart = s[1:]
        try:
            if len(hexpart) == 6:
                r = int(hexpart[0:2], 16) / 255.0
                g = int(hexpart[2:4], 16) / 255.0
                b = int(hexpart[4:6], 16) / 255.0
                return (r, g, b, 1.0)
            if len(hexpart) == 8:
                r = int(hexpart[0:2], 16) / 255.0
                g = int(hexpart[2:4], 16) / 255.0
                b = int(hexpart[4:6], 16) / 255.0
                a = int(hexpart[6:8], 16) / 255.0
                return (r, g, b, a)
            if len(hexpart) == 3:
                r = int(hexpart[0] * 2, 16) / 255.0
                g = int(hexpart[1] * 2, 16) / 255.0
                b = int(hexpart[2] * 2, 16) / 255.0
                return (r, g, b, 1.0)
        except Exception:
            return fallback
    if rgba.parse(s):
        return (rgba.red, rgba.green, rgba.blue, rgba.alpha)
    return fallback


def _set_source(cr, color, alpha_mult=1.0):
    r, g, b, a = color
    cr.set_source_rgba(r, g, b, a * alpha_mult)


def _as_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return str(value).strip().strip('"').lower() not in ("false", "0", "no", "off")


def _as_int(value: str | None, default: int) -> int:
    try:
        return max(0, int(float(str(value).strip().strip('"'))))
    except Exception:
        return default


GRUB_TEXT_SAMPLES = {
    "@TIMEOUT_NOTIFICATION_LONG@": "El sistema arrancará en 5 segundos",
    "@TIMEOUT_NOTIFICATION_MIDDLE@": "Arranque en 5 segundos",
    "@TIMEOUT_NOTIFICATION_SHORT@": "5s",
    "@KEYMAP_LONG@": "Pulsa `e` para editar las opciones de arranque",
    "@KEYMAP_MIDDLE@": "Pulsa `e` para editar",
    "@KEYMAP_SHORT@": "`e`: editar",
}


def _sample_text(text: str) -> str:
    if not text:
        return text
    out = text
    for k, v in GRUB_TEXT_SAMPLES.items():
        out = out.replace(k, v)
    return out.replace("%d", "5")


DEFAULT_MENU_ENTRIES: list[dict[str, str]] = [
    {"title": "Debian GNU/Linux", "class": "debian", "id": "debian"},
    {"title": "Opciones avanzadas para Debian", "class": "debian", "id": "advanced-debian"},
    {"title": "Windows Boot Manager", "class": "windows", "id": "windows"},
    {"title": "Memtest86+", "class": "memtest", "id": "memtest"},
]


class PreviewCanvas(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.theme_dir: Path | None = None
        self.text: str = ""
        self.selected_abs_index: int | None = None
        self.show_guides = False
        self.entries: list[dict[str, str]] = list(DEFAULT_MENU_ENTRIES)
        self.selected_entry_index: int = 0
        self.ref_w = 1920
        self.ref_h = 1080
        self.set_size_request(320, 180)
        self.connect("draw", self._on_draw)

    def set_theme(self, theme_dir: Path | None, text: str) -> None:
        self.theme_dir = Path(theme_dir) if theme_dir else None
        self.text = text or ""
        self.queue_draw()

    def set_selected(self, abs_index: int | None) -> None:
        self.selected_abs_index = abs_index
        self.queue_draw()

    def set_show_guides(self, show: bool) -> None:
        self.show_guides = bool(show)
        self.queue_draw()

    def set_entries(self, entries: list[dict[str, str]] | None) -> None:
        """Set GRUB menu entries used by the boot_menu approximation."""
        self.entries = list(entries) if entries else list(DEFAULT_MENU_ENTRIES)
        self.selected_entry_index = min(self.selected_entry_index, max(0, len(self.entries) - 1))
        self.queue_draw()

    def set_resolution(self, w: int, h: int) -> None:
        self.ref_w = max(1, w)
        self.ref_h = max(1, h)
        self.queue_draw()

    def _on_draw(self, _widget, cr):
        alloc = self.get_allocation()
        W = max(1, alloc.width)
        H = max(1, alloc.height)

        cr.set_source_rgb(0.12, 0.12, 0.14)
        cr.rectangle(0, 0, W, H)
        cr.fill()

        scale = min(W / self.ref_w, H / self.ref_h)
        draw_w = self.ref_w * scale
        draw_h = self.ref_h * scale
        ox = (W - draw_w) / 2
        oy = (H - draw_h) / 2

        cr.save()
        cr.translate(ox, oy)
        cr.scale(scale, scale)

        globals_map = {k: v for k, v in theme_model.list_global_keys(self.text)}
        desk_color = _parse_color(globals_map.get("desktop-color"), (0.18, 0.2, 0.25, 1.0))
        _set_source(cr, desk_color)
        cr.rectangle(0, 0, self.ref_w, self.ref_h)
        cr.fill()

        desk_img = globals_map.get("desktop-image")
        if desk_img and self.theme_dir:
            p = theme_model.resolve_theme_asset(self.theme_dir, desk_img)
            if p and p.exists():
                try:
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), self.ref_w, self.ref_h, False)
                    Gdk.cairo_set_source_pixbuf(cr, pix, 0, 0)
                    cr.paint()
                except Exception:
                    pass

        refs = theme_model.list_components(self.text)
        for ref in refs:
            props = theme_model.get_component_prop_map(ref)
            visible = _as_bool(props.get("visible"), True)
            selected = (self.selected_abs_index == ref.abs_index)
            rect = resolve_rect(props, self.ref_w, self.ref_h)
            if not visible:
                if selected and self.show_guides:
                    self._draw_hidden_selection(cr, ref, rect)
                continue
            self._draw_component(cr, ref, props, rect, selected)

        if self.show_guides:
            cr.set_source_rgba(1, 1, 1, 0.25)
            cr.set_line_width(2)
            cr.rectangle(0, 0, self.ref_w, self.ref_h)
            cr.stroke()

        cr.restore()

        if self.show_guides:
            cr.set_source_rgba(1, 1, 1, 0.7)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(11)
            cr.move_to(6, H - 6)
            cr.show_text(f"Vista previa aprox. {self.ref_w}x{self.ref_h}")
        return False

    def _draw_hidden_selection(self, cr, ref, rect: Rect) -> None:
        cr.save()
        cr.set_source_rgba(1.0, 0.85, 0.2, 0.9)
        cr.set_line_width(3)
        cr.set_dash([8, 6])
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.stroke()
        cr.set_dash([])
        self._draw_selection_tag(cr, ref.label + " (oculto)", rect)
        cr.restore()

    def _draw_selection_tag(self, cr, tag: str, rect: Rect) -> None:
        w = min(max(90, len(tag) * 8 + 12), max(120, rect.w))
        cr.set_source_rgba(0, 0, 0, 0.75)
        cr.rectangle(rect.x, max(0, rect.y - 20), w, 20)
        cr.fill()
        cr.set_source_rgba(1.0, 0.9, 0.4, 1.0)
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(13)
        cr.move_to(rect.x + 5, max(14, rect.y - 5))
        cr.show_text(tag[:48])

    def _draw_component(self, cr, ref, props: dict, rect: Rect, selected: bool) -> None:
        kind = ref.kind
        if kind == "label":
            self._draw_label(cr, props, rect)
        elif kind == "image":
            self._draw_image(cr, props, rect)
        elif kind == "boot_menu":
            self._draw_boot_menu(cr, props, rect)
        elif kind == "progress_bar":
            self._draw_progress_bar(cr, props, rect)
        else:
            self._draw_generic(cr, kind, rect)

        if selected and self.show_guides:
            cr.save()
            cr.set_source_rgba(1.0, 0.85, 0.2, 0.9)
            cr.set_line_width(3)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.stroke()
            self._draw_selection_tag(cr, ref.label, rect)
            cr.restore()
        elif self.show_guides:
            cr.save()
            cr.set_source_rgba(1, 1, 1, 0.10)
            cr.set_line_width(1)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.stroke()
            cr.restore()

    def _draw_text(
        self,
        cr,
        text: str,
        x: float,
        y: float,
        w: float,
        h: float,
        color,
        grub_font: str | None = None,
        align: str = "left",
        default_px: int = 16,
    ) -> None:
        if not text or w <= 0 or h <= 0:
            return
        cr.save()
        cr.rectangle(x, y, w, h)
        cr.clip()
        pf2 = find_font(self.theme_dir, grub_font)
        if pf2 is not None:
            lines = text.splitlines() or [""]
            line_height = max(1, pf2.line_height)
            if len(lines) == 1:
                # gui_list.c centers text using ascent+descent (leading is
                # only used between baselines).
                baseline = y + max(0, (h - pf2.ascent - pf2.descent) / 2) + pf2.ascent
            else:
                block_height = line_height * len(lines)
                baseline = y + max(0, (h - block_height) / 2) + pf2.ascent
            for line in lines:
                line_width = pf2.text_width(line)
                if align == "center":
                    tx = x + max(0, (w - line_width) / 2)
                elif align == "right":
                    tx = x + max(0, w - line_width)
                else:
                    tx = x
                pf2.draw_text(cr, line, tx, baseline, color)
                baseline += line_height
            cr.restore()
            return

        layout = PangoCairo.create_layout(cr)
        layout.set_text(text, -1)
        apply_font(layout, grub_font, self.theme_dir, default_px)
        # GRUB does not word-wrap; a single line is clipped to the widget width.
        layout.set_width(-1)
        lw, lh = layout.get_pixel_size()
        if align == "center":
            tx = x + max(0, (w - lw) / 2)
        elif align == "right":
            tx = x + max(0, w - lw)
        else:
            tx = x
        ty = y + max(0, (h - lh) / 2)
        _set_source(cr, color)
        cr.move_to(tx, ty)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    def _draw_label(self, cr, props, rect: Rect):
        text = _sample_text(props.get("text", ""))
        color = _parse_color(props.get("color"), (1, 1, 1, 1))
        self._draw_text(cr, text, rect.x, rect.y, rect.w, rect.h, color, props.get("font"), props.get("align", "left"))

    def _draw_image(self, cr, props, rect: Rect):
        fname = props.get("file", "")
        drawn = False
        if fname and self.theme_dir:
            p = theme_model.resolve_theme_asset(self.theme_dir, fname)
            if p and p.exists():
                try:
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), max(1, int(rect.w)), max(1, int(rect.h)), True)
                    px = rect.x + (rect.w - pix.get_width()) / 2
                    py = rect.y + (rect.h - pix.get_height()) / 2
                    Gdk.cairo_set_source_pixbuf(cr, pix, px, py)
                    cr.paint()
                    drawn = True
                except Exception:
                    drawn = False
        if not drawn:
            cr.set_source_rgba(0.4, 0.6, 0.9, 0.2)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.fill()
            self._draw_text(cr, fname or "(imagen)", rect.x + 4, rect.y, rect.w - 8, rect.h, (0.8, 0.85, 1, 0.9), "Sans 10", "center")

    def _icon_path(self, entry: dict[str, str]) -> Path | None:
        if not self.theme_dir:
            return None
        icons_dir = self.theme_dir / "icons"
        explicit = entry.get("icon", "")
        if explicit:
            p = theme_model.resolve_theme_asset(self.theme_dir, explicit)
            if p and p.exists():
                return p
        for cls in (entry.get("class", ""), entry.get("id", "")):
            if not cls:
                continue
            for ext in (".png", ".PNG"):
                p = icons_dir / f"{cls}{ext}"
                if p.is_file():
                    return p
            # GRUB also supports class.suffix.png (e.g. ubuntu.png)
            for p in icons_dir.glob(f"{cls}.*.png"):
                if p.is_file():
                    return p
        p = icons_dir / "unknown.png"
        return p if p.is_file() else None

    def _draw_icon(self, cr, entry: dict[str, str], x: float, y: float, w: float, h: float) -> None:
        p = self._icon_path(entry)
        if not p or w <= 0 or h <= 0:
            return
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), max(1, int(round(w))), max(1, int(round(h))), True)
            px = x + (w - pix.get_width()) / 2
            py = y + (h - pix.get_height()) / 2
            Gdk.cairo_set_source_pixbuf(cr, pix, px, py)
            cr.paint()
        except Exception:
            pass

    def _draw_boot_menu(self, cr, props, rect: Rect):
        menu_style = resolve_style(self.theme_dir, props.get("menu_pixmap_style"))
        draw_style(
            cr,
            menu_style,
            rect.x,
            rect.y,
            rect.w,
            rect.h,
            fill_color=(0, 0, 0, 0.55),
            border_color=(1, 1, 1, 0.25),
            radius=10,
        )

        item_color = _parse_color(props.get("item_color"), (0.75, 0.75, 0.75, 1))
        sel_color = _parse_color(props.get("selected_item_color"), (1, 1, 1, 1))
        item_h = _as_int(props.get("item_height"), 30)
        spacing = _as_int(props.get("item_spacing"), 8)
        padding = _as_int(props.get("item_padding"), 2)
        icon_w = _as_int(props.get("icon_width"), 24)
        icon_h = _as_int(props.get("icon_height"), 24)
        icon_space = _as_int(props.get("item_icon_space"), 5)
        show_scrollbar = _as_bool(props.get("scrollbar"), False)
        sb_w = _as_int(props.get("scrollbar_width"), 16) if show_scrollbar else 0

        entries = self.entries
        sel_style = resolve_style(self.theme_dir, props.get("selected_item_pixmap_style"))
        item_style = resolve_style(self.theme_dir, props.get("item_pixmap_style"))

        menu_left = menu_style.left_pad
        menu_top = menu_style.top_pad
        menu_right = menu_style.right_pad
        menu_bottom = menu_style.bottom_pad
        inner_x = rect.x + menu_left
        inner_y = rect.y + menu_top
        inner_w = max(0, rect.w - menu_left - menu_right)
        inner_h = max(0, rect.h - menu_top - menu_bottom)

        # GRUB's default scrollbar slice is "east": it occupies the menu's
        # right border. Only explicit scrollbar_left_pad reduces the text
        # viewport; do not draw a synthetic second rail over the theme art.
        frame_style = resolve_style(self.theme_dir, props.get("scrollbar_frame"))
        thumb_style = resolve_style(self.theme_dir, props.get("scrollbar_thumb"))
        # GRUB can use an empty/transparent frame box: in that case the menu's
        # own east border is the track and only the thumb image is painted.
        scrollbar_left_pad = _as_int(props.get("scrollbar_left_pad"), 2)
        scrollbar_top_pad = _as_int(props.get("scrollbar_top_pad"), 0)
        scrollbar_bottom_pad = _as_int(props.get("scrollbar_bottom_pad"), 0)
        overlay_thumb = _as_bool(props.get("scrollbar_thumb_overlay"), False)
        min_scrollbar_width = frame_style.left_pad + frame_style.right_pad
        min_scrollbar_height = (
            frame_style.top_pad + frame_style.bottom_pad
            + scrollbar_top_pad + scrollbar_bottom_pad + menu_top + menu_bottom
        )
        if not overlay_thumb:
            min_scrollbar_width += thumb_style.left_pad + thumb_style.right_pad
            min_scrollbar_height += thumb_style.top_pad + thumb_style.bottom_pad
        has_scrollbar = (
            show_scrollbar and thumb_style.found
            and min_scrollbar_width <= sb_w
            and min_scrollbar_height <= rect.h
        )
        content_x = inner_x + padding
        content_y = inner_y + padding
        content_w = max(0, inner_w - 2 * padding)
        content_h = max(0, inner_h - 2 * padding)
        if has_scrollbar and (props.get("scrollbar_slice") or "east") == "center":
            content_w = max(0, content_w - sb_w - scrollbar_left_pad - _as_int(props.get("scrollbar_right_pad"), 0))
        elif has_scrollbar and (props.get("scrollbar_slice") or "east") == "west":
            content_x += _as_int(props.get("scrollbar_right_pad"), 0)
            content_w = max(0, content_w - _as_int(props.get("scrollbar_right_pad"), 0))
        elif has_scrollbar and (props.get("scrollbar_slice") or "east") == "east":
            content_w = max(0, content_w - scrollbar_left_pad)

        max_top_pad = max(item_style.top_pad, sel_style.top_pad)
        max_bottom_pad = max(item_style.bottom_pad, sel_style.bottom_pad)
        row_step = item_h + spacing
        if row_step <= 0:
            visible_count = 1
        else:
            available = (
                rect.h + spacing - 2 * padding - max_top_pad - max_bottom_pad
                - menu_top - menu_bottom
            )
            visible_count = max(1, available // row_step)

        item_left_pad = item_style.left_pad
        item_right_pad = item_style.right_pad
        selected_left_pad = sel_style.left_pad
        selected_right_pad = sel_style.right_pad
        max_left_pad = max(item_left_pad, selected_left_pad)
        cr.save()
        cr.rectangle(content_x, content_y, content_w, content_h)
        cr.clip()
        for i, entry in enumerate(entries[:visible_count]):
            item_top = content_y + i * row_step
            is_sel = (i == self.selected_entry_index)
            row_style = sel_style if is_sel else item_style
            own_top = row_style.top_pad
            own_bottom = row_style.bottom_pad
            row_y = item_top + max_top_pad - own_top
            row_h = item_h + own_top + own_bottom
            if is_sel:
                draw_style(
                    cr,
                    sel_style,
                    content_x,
                    row_y,
                    content_w,
                    row_h,
                    fill_color=(sel_color[0], sel_color[1], sel_color[2], 0.18),
                    border_color=(sel_color[0], sel_color[1], sel_color[2], 0.5),
                    radius=5,
                )
            elif item_style.found:
                draw_style(
                    cr,
                    item_style,
                    content_x,
                    row_y,
                    content_w,
                    row_h,
                    fill_color=(0, 0, 0, 0),
                    border_color=(0, 0, 0, 0),
                    radius=5,
                )

            ih = item_h
            tx = content_x + max_left_pad + icon_w + icon_space
            if icon_w > 0 and icon_h > 0:
                ix = content_x + max_left_pad
                iy = item_top + own_top + max(0, (ih - icon_h) / 2)
                self._draw_icon(cr, entry, ix, iy, icon_w, icon_h)
                tx = ix + icon_w + icon_space
            right_pad = selected_right_pad if is_sel else item_right_pad
            text_w = max(
                0,
                content_w - max_left_pad - icon_w - icon_space - right_pad,
            )
            font_name = props.get("item_font")
            if is_sel and props.get("selected_item_font") not in (None, "", "inherit"):
                font_name = props.get("selected_item_font")
            self._draw_text(
                cr,
                entry.get("title", ""),
                tx,
                item_top + own_top,
                text_w,
                ih,
                sel_color if is_sel else item_color,
                font_name,
                "left",
                default_px=16,
            )
        cr.restore()

        if has_scrollbar and sb_w > 0 and len(entries) > visible_count:
            self._draw_scrollbar(
                cr, props, rect, inner_y, inner_h, visible_count, len(entries),
                sb_w, menu_left, menu_right,
                _as_int(props.get("scrollbar_right_pad"), 0),
                scrollbar_top_pad, scrollbar_bottom_pad,
                frame_style, thumb_style,
            )

    def _draw_scrollbar(
        self, cr, props, rect: Rect, top: float, height: float, visible: int,
        total: int, sb_w: int, menu_left: int, menu_right: int,
        right_pad: int, top_pad: int, bottom_pad: int,
        frame_style, thumb_style,
    ):
        slice_mode = props.get("scrollbar_slice") or "east"
        overlay_thumb = _as_bool(props.get("scrollbar_thumb_overlay"), False)
        if slice_mode == "west":
            sx = rect.x + max(0, menu_left - sb_w)
            viewport_x, viewport_w = rect.x, menu_left
        elif slice_mode == "center":
            sx = rect.x + rect.w - menu_right - sb_w - right_pad
            viewport_x, viewport_w = sx, sb_w
        else:
            sx = rect.x + rect.w - menu_right
            viewport_x, viewport_w = sx, menu_right
        sy = top + top_pad
        sh = max(0, height - top_pad - bottom_pad)
        cr.save()
        cr.rectangle(viewport_x, sy, max(0, viewport_w), sh)
        cr.clip()
        # An absent scrollbar_frame is GRUB's transparent frame box, not a
        # reason to hide the thumb and not a cue to synthesize another track.
        if frame_style.found:
            draw_style(cr, frame_style, sx, sy, sb_w, sh, fill_color=(0, 0, 0, 0.3), border_color=(1, 1, 1, 0.2), radius=4)

        thumb_pad = thumb_style.top_pad + thumb_style.bottom_pad
        track_len = max(0, sh - (frame_style.top_pad + frame_style.bottom_pad))
        track_top = frame_style.top_pad
        if overlay_thumb:
            track_len += thumb_pad
            track_top -= thumb_style.top_pad
        thumb_h = max(1, int(track_len * visible / max(1, total)) + 1)
        first_shown = max(0, self.selected_entry_index - visible + 1)
        if thumb_h < thumb_pad:
            thumb_h = thumb_pad
            if first_shown == 0 or total <= visible or track_len <= thumb_pad:
                thumb_offset = 0
            else:
                thumb_offset = int(
                    (track_len - thumb_pad) * first_shown / (total - visible)
                )
        else:
            thumb_offset = int(track_len * first_shown / max(1, total))
        thumb_y = sy + track_top + thumb_offset
        thumb_x = sx + frame_style.left_pad
        thumb_w = max(1, sb_w - frame_style.left_pad - frame_style.right_pad)
        if not overlay_thumb:
            thumb_x += thumb_style.left_pad
            thumb_w = max(1, thumb_w - thumb_style.left_pad - thumb_style.right_pad)
        else:
            thumb_x -= thumb_style.left_pad
        draw_style(
            cr,
            thumb_style,
            thumb_x,
            thumb_y,
            thumb_w,
            thumb_h,
            fill_color=(0, 0, 0, 0),
            border_color=(0, 0, 0, 0),
            radius=4,
        )
        cr.restore()

    def _draw_progress_bar(self, cr, props, rect: Rect):
        text_color = _parse_color(props.get("text_color"), (1, 1, 1, 1))
        color = _parse_color(props.get("color"), (0.5, 0.5, 0.5, 1))
        text = _sample_text(props.get("text", ""))
        bar_style = resolve_style(self.theme_dir, props.get("bar_style"))
        hi_style = resolve_style(self.theme_dir, props.get("highlight_style"))
        draw_style(cr, bar_style, rect.x, rect.y, rect.w, rect.h, fill_color=(color[0], color[1], color[2], 0.3), border_color=(color[0], color[1], color[2], 0.8), radius=4)
        draw_style(cr, hi_style, rect.x, rect.y, rect.w * 0.6, rect.h, fill_color=(color[0], color[1], color[2], 0.75), border_color=(0, 0, 0, 0), radius=4)
        self._draw_text(cr, text, rect.x + 4, rect.y, rect.w - 8, rect.h, text_color, props.get("font"), props.get("align", "center"))

    def _draw_generic(self, cr, kind: str, rect: Rect):
        self._draw_text(cr, f"+ {kind}", rect.x + 4, rect.y, rect.w - 8, rect.h, (0.9, 0.9, 0.9, 0.8), "Sans 10", "center")
