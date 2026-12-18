from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango, Gdk, GdkPixbuf  # noqa: E402

from ..core import theme_model


def _escape_markup(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _parse_color(value: str) -> Gdk.RGBA | None:
    v = (value or "").strip().strip('"').strip("'")
    if not v:
        return None
    rgba = Gdk.RGBA()
    # Accept #RRGGBB, #RRGGBBAA, #RGB
    if v.startswith("#"):
        hexpart = v[1:]
        if len(hexpart) in (3, 6, 8):
            try:
                if len(hexpart) == 3:
                    r = int(hexpart[0] * 2, 16)
                    g = int(hexpart[1] * 2, 16)
                    b = int(hexpart[2] * 2, 16)
                    a = 255
                elif len(hexpart) == 6:
                    r = int(hexpart[0:2], 16)
                    g = int(hexpart[2:4], 16)
                    b = int(hexpart[4:6], 16)
                    a = 255
                else:
                    # Try RRGGBBAA first; if it looks like AARRGGBB some themes use that,
                    # but RRGGBBAA is more common in web contexts. We'll assume RRGGBBAA.
                    r = int(hexpart[0:2], 16)
                    g = int(hexpart[2:4], 16)
                    b = int(hexpart[4:6], 16)
                    a = int(hexpart[6:8], 16)
                rgba.red = r / 255.0
                rgba.green = g / 255.0
                rgba.blue = b / 255.0
                rgba.alpha = a / 255.0
                return rgba
            except ValueError:
                return None
    # Fall back to Gdk parser for named colors.
    if rgba.parse(v):
        return rgba
    return None


def _rgba_to_hex(rgba: Gdk.RGBA, with_alpha: bool = False) -> str:
    r = int(round(rgba.red * 255))
    g = int(round(rgba.green * 255))
    b = int(round(rgba.blue * 255))
    a = int(round(rgba.alpha * 255))
    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    a = max(0, min(255, a))
    if with_alpha and a < 255:
        return f"#{r:02x}{g:02x}{b:02x}{a:02x}"
    return f"#{r:02x}{g:02x}{b:02x}"


def _discover_fonts(theme_dir: Path | None) -> list[str]:
    fonts: list[str] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        n = name.strip()
        if not n or n in seen:
            return
        seen.add(n)
        fonts.append(n)

    # .pf2 files in theme dir
    if theme_dir and theme_dir.is_dir():
        for p in sorted(theme_dir.glob("*.pf2")):
            add(p.name)

    # Common system font locations
    for root in [
        Path("/boot/grub/fonts"),
        Path("/boot/grub2/fonts"),
        Path("/usr/share/grub"),
        Path("/usr/share/grub2"),
    ]:
        if root.is_dir():
            for p in sorted(root.glob("*.pf2")):
                add(p.name)
            for p in sorted(root.rglob("*.pf2")):
                # avoid deep explosion but include common nested ones
                if len(fonts) > 200:
                    break
                add(p.name)
    return fonts


class ColorField(Gtk.Box):
    def __init__(self, tooltip: str = "", on_changed=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False
        self.color_button = Gtk.ColorButton()
        self.color_button.set_use_alpha(False)
        self.color_button.set_title("Seleccionar color")
        self.color_button.set_tooltip_text(tooltip or "Seleccionar color")
        self.color_button.connect("color-set", self._on_color_set)
        self.pack_start(self.color_button, False, False, 0)

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("#RRGGBB")
        self.entry.set_tooltip_text(tooltip or "Color en formato #RRGGBB")
        self.entry.set_width_chars(12)
        self.entry.connect("changed", self._on_entry_changed)
        self.pack_start(self.entry, False, False, 0)

        self.show_all()

    def _on_color_set(self, _btn):
        if self._loading:
            return
        rgba = self.color_button.get_rgba()
        self._loading = True
        try:
            self.entry.set_text(_rgba_to_hex(rgba))
        finally:
            self._loading = False
        if self.on_changed:
            self.on_changed()

    def _on_entry_changed(self, _entry):
        if self._loading:
            return
        rgba = _parse_color(self.entry.get_text())
        if rgba:
            self._loading = True
            try:
                self.color_button.set_rgba(rgba)
            finally:
                self._loading = False
        if self.on_changed:
            self.on_changed()

    def get_value(self) -> str:
        return self.entry.get_text().strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            self.entry.set_text(value or "")
            rgba = _parse_color(value or "")
            if rgba:
                self.color_button.set_rgba(rgba)
        finally:
            self._loading = False


class FontField(Gtk.Box):
    def __init__(self, tooltip: str = "", on_changed=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False
        self.combo = Gtk.ComboBoxText.new_with_entry()
        self.combo.set_tooltip_text(tooltip or "Nombre de fuente GRUB (ej. DejaVu Sans Regular 16) o archivo .pf2")
        self.combo.connect("changed", self._on_changed)
        entry = self.combo.get_child()
        if isinstance(entry, Gtk.Entry):
            entry.connect("changed", self._on_changed)
            entry.set_placeholder_text("Ej. DejaVu Sans Regular 16")
        self.pack_start(self.combo, True, True, 0)
        self.show_all()

    def _on_changed(self, *_args):
        if self._loading:
            return
        if self.on_changed:
            self.on_changed()

    def get_value(self) -> str:
        # Prefer entry text (editable).
        entry = self.combo.get_child()
        if isinstance(entry, Gtk.Entry):
            return entry.get_text().strip()
        text = self.combo.get_active_text()
        return (text or "").strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            entry = self.combo.get_child()
            if isinstance(entry, Gtk.Entry):
                entry.set_text(value or "")
            else:
                # Fallback
                self.combo.prepend_text(value or "")
                self.combo.set_active(0)
        finally:
            self._loading = False

    def set_choices(self, choices: list[str]) -> None:
        current = self.get_value()
        self._loading = True
        try:
            self.combo.remove_all()
            for c in choices:
                self.combo.append_text(c)
            entry = self.combo.get_child()
            if isinstance(entry, Gtk.Entry):
                entry.set_text(current)
        finally:
            self._loading = False


class ImageField(Gtk.Box):
    def __init__(self, tooltip: str = "", on_changed=None, theme_dir_getter=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.on_changed = on_changed
        self.theme_dir_getter = theme_dir_getter
        self._loading = False

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("background.png")
        self.entry.set_tooltip_text(tooltip or "Ruta de imagen (relativa al tema)")
        self.entry.connect("changed", self._on_changed)
        self.pack_start(self.entry, True, True, 0)

        btn = Gtk.Button(label="Buscar…")
        btn.connect("clicked", self._on_browse)
        self.pack_start(btn, False, False, 0)

        self.preview = Gtk.Image()
        self.preview.set_size_request(48, 27)
        self.pack_start(self.preview, False, False, 0)

        self.show_all()

    def _on_changed(self, *_args):
        if not self._loading:
            self._update_preview()
            if self.on_changed:
                self.on_changed()

    def _on_browse(self, _btn):
        chooser = Gtk.FileChooserDialog(
            title="Seleccionar imagen",
            parent=self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Imágenes")
        for pat in ["*.png", "*.jpg", "*.jpeg", "*.tga", "*.bmp"]:
            flt.add_pattern(pat)
            flt.add_pattern(pat.upper())
        chooser.add_filter(flt)
        flt_any = Gtk.FileFilter()
        flt_any.set_name("Todos")
        flt_any.add_pattern("*")
        chooser.add_filter(flt_any)

        theme_dir = self.theme_dir_getter() if self.theme_dir_getter else None
        if theme_dir and Path(theme_dir).is_dir():
            chooser.set_current_folder(str(theme_dir))
        resp = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if resp != Gtk.ResponseType.OK or not filename:
            return
        path = Path(filename)
        if theme_dir:
            try:
                rel = path.resolve().relative_to(Path(theme_dir).resolve())
                self.set_value(str(rel))
                return
            except Exception:
                pass
        self.set_value(str(path))

    def _update_preview(self) -> None:
        value = self.get_value()
        theme_dir = self.theme_dir_getter() if self.theme_dir_getter else None
        if not value or not theme_dir:
            self.preview.clear()
            return
        p = theme_model.resolve_theme_asset(Path(theme_dir), value)
        if not p or not p.exists() or not p.is_file():
            self.preview.clear()
            return
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), 64, 36, True)
            self.preview.set_from_pixbuf(pix)
        except Exception:
            self.preview.clear()

    def get_value(self) -> str:
        return self.entry.get_text().strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            self.entry.set_text(value or "")
        finally:
            self._loading = False
        self._update_preview()


class ThemeEditor(Gtk.Box):
    def __init__(self, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False
        self.theme_dir: Path | None = None

        self.notebook = Gtk.Notebook()
        self.pack_start(self.notebook, True, True, 0)

        # --- Visual tab ---
        visual_outer = Gtk.ScrolledWindow()
        visual_outer.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.visual_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.visual_box.set_border_width(10)
        visual_outer.add(self.visual_box)
        self.notebook.append_page(visual_outer, Gtk.Label(label="Visual (básico)"))

        self._fields: dict[str, object] = {}
        self._build_visual_form()

        # --- Text tab ---
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.textview = Gtk.TextView()
        self.textview.set_monospace(True)
        self.textview.set_wrap_mode(Gtk.WrapMode.NONE)
        font = Pango.FontDescription("Monospace 10")
        self.textview.modify_font(font)
        self.buffer = self.textview.get_buffer()
        self.buffer.connect("changed", self._on_buffer_changed)
        scrolled.add(self.textview)
        text_box.pack_start(scrolled, True, True, 0)

        hint = Gtk.Label(label="Consejo: el editor de texto es la fuente de verdad. El formulario edita propiedades comunes.")
        hint.set_xalign(0)
        hint.set_line_wrap(True)
        hint.get_style_context().add_class("dim-label")
        text_box.pack_start(hint, False, False, 0)
        self.notebook.append_page(text_box, Gtk.Label(label="Texto (theme.txt)"))

        self.show_all()

    def _build_visual_form(self) -> None:
        self.visual_box.pack_start(self._section_label("General"), False, False, 0)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.visual_box.pack_start(grid, False, False, 0)

        row = 0
        row = self._add_text_field(grid, row, "title-text", "Título (title-text)", "Texto mostrado como título (puede estar vacío)")
        row = self._add_image_field(grid, row, "desktop-image", "Fondo (desktop-image)", "Imagen de fondo (relativa al tema)")
        row = self._add_color_field(grid, row, "desktop-color", "Color de fondo (desktop-color)", "Ej. #2e3440")
        row = self._add_font_field(grid, row, "terminal-font", "Fuente terminal (terminal-font)", "Ej. DejaVu Sans Regular 14")

        self.visual_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)
        self.visual_box.pack_start(self._section_label("Menú de arranque (+ boot_menu)"), False, False, 0)
        grid2 = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.visual_box.pack_start(grid2, False, False, 0)

        row = 0
        row = self._add_text_field(grid2, row, "boot_menu.left", "left", "Ej. 15% o 50%-200")
        row = self._add_text_field(grid2, row, "boot_menu.top", "top", "Ej. 20%")
        row = self._add_text_field(grid2, row, "boot_menu.width", "width", "Ej. 70%")
        row = self._add_text_field(grid2, row, "boot_menu.height", "height", "Ej. 50%")
        row = self._add_font_field(grid2, row, "boot_menu.item_font", "item_font", "Ej. DejaVu Sans Regular 16")
        row = self._add_color_field(grid2, row, "boot_menu.item_color", "item_color", "Ej. #cccccc")
        row = self._add_color_field(grid2, row, "boot_menu.selected_item_color", "selected_item_color", "Ej. #ffffff")
        row = self._add_text_field(grid2, row, "boot_menu.item_height", "item_height", "Ej. 36")
        row = self._add_text_field(grid2, row, "boot_menu.item_spacing", "item_spacing", "Ej. 10")
        row = self._add_text_field(grid2, row, "boot_menu.icon_width", "icon_width", "Ej. 32")
        row = self._add_text_field(grid2, row, "boot_menu.icon_height", "icon_height", "Ej. 32")

        # Actions
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_box.set_margin_top(8)
        self.visual_box.pack_start(btn_box, False, False, 0)

        btn_apply = Gtk.Button(label="Aplicar formulario al texto")
        btn_apply.connect("clicked", lambda *_: self.apply_visual_to_text())
        btn_box.pack_start(btn_apply, False, False, 0)

        btn_reload = Gtk.Button(label="Recargar formulario desde texto")
        btn_reload.connect("clicked", lambda *_: self.refresh_visual_from_text())
        btn_box.pack_start(btn_reload, False, False, 0)

        note = Gtk.Label(
            label=(
                "Nota: el formulario cubre propiedades comunes del MVP. "
                "Para opciones avanzadas (otros bloques/propiedades), usa la pestaña de texto."
            )
        )
        note.set_xalign(0)
        note.set_line_wrap(True)
        note.get_style_context().add_class("dim-label")
        self.visual_box.pack_start(note, False, False, 6)

    def _section_label(self, text: str) -> Gtk.Label:
        lbl = Gtk.Label()
        lbl.set_markup(f"<b>{_escape_markup(text)}</b>")
        lbl.set_xalign(0)
        return lbl

    def _add_row_label(self, grid: Gtk.Grid, row: int, label: str) -> None:
        lbl = Gtk.Label(label=label)
        lbl.set_xalign(0)
        grid.attach(lbl, 0, row, 1, 1)

    def _add_text_field(self, grid: Gtk.Grid, row: int, key: str, label: str, tooltip: str) -> int:
        self._add_row_label(grid, row, label)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        entry.set_placeholder_text(tooltip)
        entry.set_tooltip_text(tooltip)
        entry.connect("changed", self._on_visual_changed)
        grid.attach(entry, 1, row, 1, 1)
        self._fields[key] = entry
        return row + 1

    def _add_color_field(self, grid: Gtk.Grid, row: int, key: str, label: str, tooltip: str) -> int:
        self._add_row_label(grid, row, label)
        field = ColorField(tooltip=tooltip, on_changed=self._on_visual_changed)
        grid.attach(field, 1, row, 1, 1)
        self._fields[key] = field
        return row + 1

    def _add_font_field(self, grid: Gtk.Grid, row: int, key: str, label: str, tooltip: str) -> int:
        self._add_row_label(grid, row, label)
        field = FontField(tooltip=tooltip, on_changed=self._on_visual_changed)
        field.set_hexpand(True)
        grid.attach(field, 1, row, 1, 1)
        self._fields[key] = field
        return row + 1

    def _add_image_field(self, grid: Gtk.Grid, row: int, key: str, label: str, tooltip: str) -> int:
        self._add_row_label(grid, row, label)
        field = ImageField(tooltip=tooltip, on_changed=self._on_visual_changed, theme_dir_getter=lambda: self.theme_dir)
        field.set_hexpand(True)
        grid.attach(field, 1, row, 1, 1)
        self._fields[key] = field
        return row + 1

    def _on_buffer_changed(self, _buf):
        if self._loading:
            return
        if self.on_changed:
            self.on_changed()

    def _on_visual_changed(self, *_args):
        if self._loading:
            return
        if self.on_changed:
            self.on_changed()

    def set_theme_dir(self, theme_dir: Path | None) -> None:
        self.theme_dir = Path(theme_dir) if theme_dir else None
        self._refresh_font_choices()
        # Refresh image previews
        for field in self._fields.values():
            if isinstance(field, ImageField):
                field._update_preview()

    def _refresh_font_choices(self) -> None:
        choices = _discover_fonts(self.theme_dir)
        # Add common names as hints (even if not installed as pf2 name mapping is imperfect)
        common = [
            "DejaVu Sans Regular 16",
            "DejaVu Sans Bold 16",
            "DejaVu Sans Regular 14",
            "Unifont Regular 16",
            "Terminus Regular 14",
        ]
        merged: list[str] = []
        seen: set[str] = set()
        for v in common + choices:
            if v not in seen:
                seen.add(v)
                merged.append(v)
        for key, field in self._fields.items():
            if isinstance(field, FontField):
                field.set_choices(merged)

    def get_text(self) -> str:
        start = self.buffer.get_start_iter()
        end = self.buffer.get_end_iter()
        return self.buffer.get_text(start, end, True)

    def set_text(self, text: str) -> None:
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        self.refresh_visual_from_text()

    def _get_field_value(self, key: str) -> str:
        field = self._fields[key]
        if isinstance(field, Gtk.Entry):
            return field.get_text().strip()
        return field.get_value()  # type: ignore[attr-defined]

    def _set_field_value(self, key: str, value: str) -> None:
        field = self._fields[key]
        if isinstance(field, Gtk.Entry):
            field.set_text(value)
        else:
            field.set_value(value)  # type: ignore[attr-defined]

    def refresh_visual_from_text(self) -> None:
        text = self.get_text()
        self._loading = True
        try:
            for key in ("title-text", "desktop-image", "desktop-color", "terminal-font"):
                val = theme_model.get_global(text, key) or ""
                self._set_field_value(key, val)
            for key in (
                "left", "top", "width", "height", "item_font", "item_color",
                "selected_item_color", "item_height", "item_spacing", "icon_width", "icon_height",
            ):
                val = theme_model.get_component_property(text, "boot_menu", key) or ""
                self._set_field_value(f"boot_menu.{key}", val)
        finally:
            self._loading = False
        # Update previews outside loading suppression not necessary; _update_preview handles it.

    def apply_visual_to_text(self) -> None:
        text = self.get_text()
        # Globals
        for key in ("title-text", "desktop-image", "desktop-color", "terminal-font"):
            val = self._get_field_value(key)
            if val == "" and key != "title-text":
                continue
            text = theme_model.set_global(text, key, val)
        # boot_menu
        for key in (
            "left", "top", "width", "height", "item_font", "item_color",
            "selected_item_color", "item_height", "item_spacing", "icon_width", "icon_height",
        ):
            val = self._get_field_value(f"boot_menu.{key}")
            if val == "":
                continue
            text = theme_model.set_component_property(text, "boot_menu", key, val)

        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        self.refresh_visual_from_text()
        if self.on_changed:
            self.on_changed()
