from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Pango, PangoCairo  # noqa: E402

from ..core import theme_model
from ..core.layout import resolve_rect, Rect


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
    # Replace %d with sample
    out = out.replace("%d", "5")
    return out


class PreviewCanvas(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.theme_dir: Path | None = None
        self.text: str = ""
        self.selected_abs_index: int | None = None
        self.ref_w = 1920
        self.ref_h = 1080
        self.set_size_request(320, 180)
        self.connect("draw", self._on_draw)

    def set_theme(self, theme_dir: Path | None, text: str) -> None:
        self.theme_dir = theme_dir
        self.text = text or ""
        self.queue_draw()

    def set_selected(self, abs_index: int | None) -> None:
        self.selected_abs_index = abs_index
        self.queue_draw()

    def set_resolution(self, w: int, h: int) -> None:
        self.ref_w = max(1, w)
        self.ref_h = max(1, h)
        self.queue_draw()

    def _on_draw(self, _widget, cr):
        alloc = self.get_allocation()
        W = max(1, alloc.width)
        H = max(1, alloc.height)

        # background
        cr.set_source_rgb(0.12, 0.12, 0.14)
        cr.rectangle(0, 0, W, H)
        cr.fill()

        # letterbox fit
        scale = min(W / self.ref_w, H / self.ref_h)
        draw_w = self.ref_w * scale
        draw_h = self.ref_h * scale
        ox = (W - draw_w) / 2
        oy = (H - draw_h) / 2

        cr.save()
        cr.translate(ox, oy)
        cr.scale(scale, scale)

        # theme background
        globals_map = {k: v for k, v in theme_model.list_global_keys(self.text)}
        desk_color = _parse_color(globals_map.get("desktop-color"), (0.18, 0.2, 0.25, 1.0))
        _set_source(cr, desk_color)
        cr.rectangle(0, 0, self.ref_w, self.ref_h)
        cr.fill()

        # desktop image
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

        # draw components
        refs = theme_model.list_components(self.text)
        for ref in refs:
            props = theme_model.get_component_prop_map(ref)
            visible = props.get("visible", "true").strip().lower() not in ("false", "0", "no")
            if not visible:
                continue
            rect = resolve_rect(props, self.ref_w, self.ref_h)
            selected = (self.selected_abs_index == ref.abs_index)
            self._draw_component(cr, ref, props, rect, selected)

        # border
        cr.set_source_rgba(1, 1, 1, 0.25)
        cr.set_line_width(2)
        cr.rectangle(0, 0, self.ref_w, self.ref_h)
        cr.stroke()

        cr.restore()

        # info label
        cr.set_source_rgba(1, 1, 1, 0.7)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(11)
        cr.move_to(6, H - 6)
        cr.show_text(f"Vista previa aprox. {self.ref_w}x{self.ref_h}")
        return False

    def _draw_component(self, cr, ref, props: dict, rect: Rect, selected: bool) -> None:
        # container
        if selected:
            cr.set_source_rgba(1.0, 0.85, 0.2, 0.25)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.fill()
            cr.set_source_rgba(1.0, 0.85, 0.2, 0.95)
            cr.set_line_width(3)
        else:
            cr.set_source_rgba(1, 1, 1, 0.08)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.25)
            cr.set_line_width(1)
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.stroke()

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

        # label tag
        tag = ref.label
        if selected:
            cr.set_source_rgba(0, 0, 0, 0.7)
            cr.rectangle(rect.x, max(0, rect.y - 18), min(rect.w, max(80, len(tag) * 7 + 10)), 18)
            cr.fill()
            cr.set_source_rgba(1.0, 0.9, 0.4, 1.0)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(12)
            cr.move_to(rect.x + 4, max(12, rect.y - 5))
            cr.show_text(tag[:40])

    def _draw_text(self, cr, text: str, x, y, w, h, color, font_desc: str | None = None, align="left"):
        if not text:
            return
        layout = PangoCairo.create_layout(cr)
        layout.set_text(text, -1)
        desc = Pango.FontDescription(font_desc or "Sans 12")
        layout.set_font_description(desc)
        layout.set_width(max(1, w) * Pango.SCALE)
        if align == "center":
            layout.set_alignment(Pango.Alignment.CENTER)
        elif align == "right":
            layout.set_alignment(Pango.Alignment.RIGHT)
        else:
            layout.set_alignment(Pango.Alignment.LEFT)
        lw, lh = layout.get_pixel_size()
        # vertically center-ish
        ty = y + max(0, (h - lh) / 2)
        _set_source(cr, color)
        cr.move_to(x, ty)
        PangoCairo.show_layout(cr, layout)

    def _draw_label(self, cr, props, rect: Rect):
        text = _sample_text(props.get("text", ""))
        color = _parse_color(props.get("color"), (1, 1, 1, 1))
        font = props.get("font")
        align = props.get("align", "left")
        self._draw_text(cr, text, rect.x, rect.y, rect.w, rect.h, color, font, align)

    def _draw_image(self, cr, props, rect: Rect):
        fname = props.get("file", "")
        drawn = False
        if fname and self.theme_dir:
            p = theme_model.resolve_theme_asset(self.theme_dir, fname)
            if p and p.exists():
                try:
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), rect.w, rect.h, True)
                    # center inside rect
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

    def _draw_boot_menu(self, cr, props, rect: Rect):
        item_color = _parse_color(props.get("item_color"), (0.7, 0.7, 0.7, 1))
        sel_color = _parse_color(props.get("selected_item_color"), (1, 1, 1, 1))
        font = props.get("item_font")
        item_h = max(18, min(rect.h // 4, int(float(props.get("item_height", "30") or 30))))
        spacing = max(2, int(float(props.get("item_spacing", "8") or 8)))
        icon_w = int(float(props.get("icon_width", "24") or 24))
        icon_h = int(float(props.get("icon_height", "24") or 24))

        # frame
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.fill()

        entries = ["Ubuntu", "Opciones avanzadas", "Windows Boot Manager", "Memtest86+"]
        y = rect.y + 8
        for i, name in enumerate(entries):
            if y + item_h > rect.y + rect.h - 4:
                break
            is_sel = (i == 0)
            if is_sel:
                cr.set_source_rgba(sel_color[0], sel_color[1], sel_color[2], 0.15)
                cr.rectangle(rect.x + 4, y, rect.w - 8, item_h)
                cr.fill()
            # icon placeholder
            ix = rect.x + 10
            iy = y + max(0, (item_h - icon_h) / 2)
            cr.set_source_rgba(0.6, 0.6, 0.6, 0.6)
            cr.rectangle(ix, iy, icon_w, icon_h)
            cr.stroke()
            tx = ix + icon_w + 10
            self._draw_text(cr, name, tx, y, rect.w - (tx - rect.x) - 10, item_h, sel_color if is_sel else item_color, font, "left")
            y += item_h + spacing

    def _draw_progress_bar(self, cr, props, rect: Rect):
        color = _parse_color(props.get("color"), (0.5, 0.5, 0.5, 1))
        text_color = _parse_color(props.get("text_color"), (1, 1, 1, 1))
        text = _sample_text(props.get("text", ""))
        # bar background
        cr.set_source_rgba(color[0], color[1], color[2], 0.25)
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.fill()
        # progress fill
        cr.set_source_rgba(color[0], color[1], color[2], 0.75)
        cr.rectangle(rect.x, rect.y, rect.w * 0.6, rect.h)
        cr.fill()
        cr.set_source_rgba(color[0], color[1], color[2], 1)
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.stroke()
        self._draw_text(cr, text, rect.x + 4, rect.y, rect.w - 8, rect.h, text_color, props.get("font"), props.get("align", "center"))

    def _draw_generic(self, cr, kind: str, rect: Rect):
        self._draw_text(cr, f"+ {kind}", rect.x + 4, rect.y, rect.w - 8, rect.h, (0.9, 0.9, 0.9, 0.8), "Sans 10", "center")
