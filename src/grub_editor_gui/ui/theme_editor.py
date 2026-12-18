from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from ..core import theme_model


COMMON_RESOLUTIONS = ["auto", "1024x768", "1280x720", "1366x768", "1600x900", "1920x1080"]


class ThemeEditor(Gtk.Box):
    def __init__(self, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False

        self.notebook = Gtk.Notebook()
        self.pack_start(self.notebook, True, True, 0)

        # --- Visual tab ---
        visual_outer = Gtk.ScrolledWindow()
        visual_outer.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.visual_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.visual_box.set_border_width(10)
        visual_outer.add(self.visual_box)
        self.notebook.append_page(visual_outer, Gtk.Label(label="Visual (básico)"))

        self._fields: dict[str, Gtk.Entry] = {}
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
        row = self._add_field(grid, row, "title-text", "Título (title-text)", "Texto mostrado como título (puede estar vacío)")
        row = self._add_field(grid, row, "desktop-image", "Fondo (desktop-image)", "Archivo de imagen, ej. background.png")
        row = self._add_field(grid, row, "desktop-color", "Color de fondo (desktop-color)", "Ej. #2e3440")
        row = self._add_field(grid, row, "terminal-font", "Fuente terminal (terminal-font)", "Ej. Unifont Regular 16")

        self.visual_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)
        self.visual_box.pack_start(self._section_label("Menú de arranque (+ boot_menu)"), False, False, 0)
        grid2 = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.visual_box.pack_start(grid2, False, False, 0)

        row = 0
        row = self._add_field(grid2, row, "boot_menu.left", "left", "Ej. 15%")
        row = self._add_field(grid2, row, "boot_menu.top", "top", "Ej. 20%")
        row = self._add_field(grid2, row, "boot_menu.width", "width", "Ej. 70%")
        row = self._add_field(grid2, row, "boot_menu.height", "height", "Ej. 50%")
        row = self._add_field(grid2, row, "boot_menu.item_font", "item_font", "Ej. Unifont Regular 16")
        row = self._add_field(grid2, row, "boot_menu.item_color", "item_color", "Ej. #cccccc")
        row = self._add_field(grid2, row, "boot_menu.selected_item_color", "selected_item_color", "Ej. #ffffff")
        row = self._add_field(grid2, row, "boot_menu.item_height", "item_height", "Ej. 36")
        row = self._add_field(grid2, row, "boot_menu.item_spacing", "item_spacing", "Ej. 10")
        row = self._add_field(grid2, row, "boot_menu.icon_width", "icon_width", "Ej. 32")
        row = self._add_field(grid2, row, "boot_menu.icon_height", "icon_height", "Ej. 32")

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
        lbl.set_markup(f"<b>{GLib_markup_escape(text)}</b>")
        lbl.set_xalign(0)
        return lbl

    def _add_field(self, grid: Gtk.Grid, row: int, key: str, label: str, tooltip: str) -> int:
        lbl = Gtk.Label(label=label)
        lbl.set_xalign(0)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        entry.set_placeholder_text(tooltip)
        entry.set_tooltip_text(tooltip)
        entry.connect("changed", self._on_visual_changed)
        grid.attach(lbl, 0, row, 1, 1)
        grid.attach(entry, 1, row, 1, 1)
        self._fields[key] = entry
        return row + 1

    def _on_buffer_changed(self, _buf):
        if self._loading:
            return
        if self.on_changed:
            self.on_changed()

    def _on_visual_changed(self, _entry):
        if self._loading:
            return
        # Don't auto-apply to text on every keystroke; mark as changed only.
        if self.on_changed:
            self.on_changed()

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

    def refresh_visual_from_text(self) -> None:
        text = self.get_text()
        self._loading = True
        try:
            # Globals
            for key in ("title-text", "desktop-image", "desktop-color", "terminal-font"):
                val = theme_model.get_global(text, key) or ""
                self._fields[key].set_text(val)
            # boot_menu
            for key in (
                "left", "top", "width", "height", "item_font", "item_color",
                "selected_item_color", "item_height", "item_spacing", "icon_width", "icon_height",
            ):
                val = theme_model.get_component_property(text, "boot_menu", key) or ""
                self._fields[f"boot_menu.{key}"].set_text(val)
        finally:
            self._loading = False

    def apply_visual_to_text(self) -> None:
        text = self.get_text()
        # Globals
        for key in ("title-text", "desktop-image", "desktop-color", "terminal-font"):
            val = self._fields[key].get_text().strip()
            # Allow empty title-text explicitly; skip others if empty to avoid junk.
            if val == "" and key != "title-text":
                continue
            text = theme_model.set_global(text, key, val)
        # boot_menu
        for key in (
            "left", "top", "width", "height", "item_font", "item_color",
            "selected_item_color", "item_height", "item_spacing", "icon_width", "icon_height",
        ):
            val = self._fields[f"boot_menu.{key}"].get_text().strip()
            if val == "":
                continue
            text = theme_model.set_component_property(text, "boot_menu", key, val)

        # Update text buffer (preserve cursor best-effort: just reset)
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        # Reload visual to reflect normalized values
        self.refresh_visual_from_text()
        if self.on_changed:
            self.on_changed()


def GLib_markup_escape(text: str) -> str:
    # Minimal escape to avoid importing GLib just for this.
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )
