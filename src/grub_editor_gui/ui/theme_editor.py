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
    if rgba.parse(v):
        return rgba
    return None


def _rgba_to_hex(rgba: Gdk.RGBA, with_alpha: bool = False) -> str:
    r = max(0, min(255, int(round(rgba.red * 255))))
    g = max(0, min(255, int(round(rgba.green * 255))))
    b = max(0, min(255, int(round(rgba.blue * 255))))
    a = max(0, min(255, int(round(rgba.alpha * 255))))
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

    if theme_dir and theme_dir.is_dir():
        for p in sorted(theme_dir.glob("*.pf2")):
            add(p.name)
    for root in [Path("/boot/grub/fonts"), Path("/boot/grub2/fonts"), Path("/usr/share/grub"), Path("/usr/share/grub2")]:
        if root.is_dir():
            for p in sorted(root.rglob("*.pf2")):
                if len(fonts) > 200:
                    break
                add(p.name)
    for n in ["DejaVu Sans Regular 16", "DejaVu Sans Regular 14", "DejaVu Sans Bold 16", "Unifont Regular 16", "Terminus Regular 14", "Terminus Regular 16"]:
        add(n)
    return fonts


class ColorField(Gtk.Box):
    def __init__(self, tooltip: str = "", on_changed=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False
        self.color_button = Gtk.ColorButton()
        self.color_button.set_use_alpha(False)
        self.color_button.set_title("Seleccionar color")
        self.color_button.set_tooltip_text(tooltip)
        self.color_button.connect("color-set", self._on_color_set)
        self.pack_start(self.color_button, False, False, 0)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("#RRGGBB")
        self.entry.set_width_chars(12)
        self.entry.set_tooltip_text(tooltip)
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
        self.combo.set_hexpand(True)
        self.combo.set_tooltip_text(tooltip)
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
        entry = self.combo.get_child()
        if isinstance(entry, Gtk.Entry):
            return entry.get_text().strip()
        return (self.combo.get_active_text() or "").strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            entry = self.combo.get_child()
            if isinstance(entry, Gtk.Entry):
                entry.set_text(value or "")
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
        self.entry.set_hexpand(True)
        self.entry.set_placeholder_text("imagen.png")
        self.entry.set_tooltip_text(tooltip)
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
            flt.add_pattern(pat); flt.add_pattern(pat.upper())
        chooser.add_filter(flt)
        flt_any = Gtk.FileFilter(); flt_any.set_name("Todos"); flt_any.add_pattern("*"); chooser.add_filter(flt_any)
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
                self.set_value(str(rel)); return
            except Exception:
                pass
        self.set_value(str(path))

    def _update_preview(self) -> None:
        value = self.get_value()
        theme_dir = self.theme_dir_getter() if self.theme_dir_getter else None
        if not value or not theme_dir:
            self.preview.clear(); return
        p = theme_model.resolve_theme_asset(Path(theme_dir), value)
        if not p or not p.exists() or not p.is_file():
            self.preview.clear(); return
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


class BoolField(Gtk.CheckButton):
    def __init__(self, label: str = "", on_changed=None):
        super().__init__(label=label or "Activado")
        self._on_changed_cb = on_changed
        self.connect("toggled", self._on_toggled)

    def _on_toggled(self, _w):
        if self._on_changed_cb:
            self._on_changed_cb()

    def get_value(self) -> str:
        return "true" if self.get_active() else "false"

    def set_value(self, value: str) -> None:
        v = (value or "").strip().lower()
        self.set_active(v in {"true", "1", "yes", "y"})


GRUB_TEXT_VARS = [
    ("@TIMEOUT_NOTIFICATION_LONG@", "Cuenta regresiva larga", "Ej: El sistema arrancará en %d segundos"),
    ("@TIMEOUT_NOTIFICATION_MIDDLE@", "Cuenta regresiva media", "Ej: Arranque en %d segundos"),
    ("@TIMEOUT_NOTIFICATION_SHORT@", "Cuenta regresiva corta", "Ej: %ds"),
    ("@KEYMAP_LONG@", "Aviso largo de teclado", "Ej: Pulsa `e` para editar las opciones de arranque"),
    ("@KEYMAP_MIDDLE@", "Aviso medio de teclado", "Ej: Pulsa `e` para editar"),
    ("@KEYMAP_SHORT@", "Aviso corto de teclado", "Ej: `e`: editar"),
]


class TextVarField(Gtk.Box):
    """Entry with a button to insert GRUB text variables."""

    def __init__(self, tooltip: str = "", on_changed=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._on_changed = on_changed
        self._loading = False
        self.entry = Gtk.Entry()
        self.entry.set_hexpand(True)
        self.entry.set_placeholder_text(tooltip)
        self.entry.set_tooltip_text(tooltip)
        self.entry.connect("changed", self._on_entry_changed)
        self.pack_start(self.entry, True, True, 0)

        btn = Gtk.MenuButton(label="@ Var")
        btn.set_tooltip_text("Insertar variable de texto GRUB")
        menu = Gtk.Menu()
        for var, desc, example in GRUB_TEXT_VARS:
            item = Gtk.MenuItem(label=f"{var}  —  {desc}")
            item.set_tooltip_text(example)
            item.connect("activate", self._on_insert, var)
            menu.append(item)
        menu.show_all()
        btn.set_popup(menu)
        self.pack_start(btn, False, False, 0)
        self.show_all()

    def _on_entry_changed(self, *_):
        if self._loading:
            return
        if self._on_changed:
            self._on_changed()

    def _on_insert(self, _item, var: str):
        pos = self.entry.get_position()
        text = self.entry.get_text()
        new = text[:pos] + var + text[pos:]
        self.entry.set_text(new)
        self.entry.set_position(pos + len(var))
        self.entry.grab_focus()
        if self._on_changed:
            self._on_changed()

    def get_value(self) -> str:
        return self.entry.get_text().strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            self.entry.set_text(value or "")
        finally:
            self._loading = False


class ChoiceField(Gtk.ComboBoxText):
    def __init__(self, choices: list[str], tooltip: str = "", on_changed=None):
        super().__init__()
        self._loading = False
        self._on_changed_cb = on_changed
        for c in choices:
            self.append_text(c)
        self.set_tooltip_text(tooltip)
        self.connect("changed", self._on_changed)

    def _on_changed(self, *_):
        if self._loading:
            return
        if self._on_changed_cb:
            self._on_changed_cb()

    def get_value(self) -> str:
        return (self.get_active_text() or "").strip()

    def set_value(self, value: str) -> None:
        self._loading = True
        try:
            # ensure value present
            found = False
            model = self.get_model()
            for i, row in enumerate(model):
                if row[0] == value:
                    self.set_active(i); found = True; break
            if not found:
                if value:
                    self.append_text(value)
                    # set last
                    model = self.get_model()
                    self.set_active(len(model) - 1)
                else:
                    self.set_active(-1)
        finally:
            self._loading = False


# Field spec: (key, label, kind, tooltip, extra)
# kind: text, color, font, image, bool, choice
GLOBAL_FIELDS_BASIC = [
    ("desktop-image", "Fondo (desktop-image)", "image", "Imagen de fondo"),
    ("desktop-color", "Color de fondo (desktop-color)", "color", "Color de fondo"),
    ("title-text", "Título (title-text)", "text", "Texto de título"),
]
GLOBAL_FIELDS_ADV = [
    ("title-font", "Fuente título (title-font)", "font", "Fuente del título"),
    ("title-color", "Color título (title-color)", "color", "Color del título"),
    ("message-font", "Fuente mensaje (message-font)", "font", "Fuente de mensajes"),
    ("message-color", "Color mensaje (message-color)", "color", "Color de mensajes"),
    ("terminal-font", "Fuente terminal (terminal-font)", "font", "Fuente del terminal"),
    ("terminal-box", "Caja terminal (terminal-box)", "text", "Patrón ej. terminal_*.png"),
]

COMPONENT_SCHEMAS: dict[str, dict[str, list[tuple]]] = {
    "label": {
        "basic": [
            ("text", "text", "grubtext", "Texto a mostrar"),
            ("font", "font", "font", "Fuente"),
            ("color", "color", "color", "Color"),
            ("left", "left", "text", "Posición X (px, %, o expresión)"),
            ("top", "top", "text", "Posición Y"),
            ("width", "width", "text", "Ancho"),
            ("height", "height", "text", "Alto"),
            ("align", "align", "choice", "Alineación", ["", "left", "center", "right"]),
        ],
        "advanced": [
            ("id", "id", "text", "Identificador"),
            ("visible", "visible", "bool", "Visible"),
        ],
    },
    "image": {
        "basic": [
            ("file", "file", "image", "Archivo de imagen"),
            ("left", "left", "text", "Posición X"),
            ("top", "top", "text", "Posición Y"),
            ("width", "width", "text", "Ancho"),
            ("height", "height", "text", "Alto"),
        ],
        "advanced": [
            ("id", "id", "text", "Identificador"),
            ("visible", "visible", "bool", "Visible"),
        ],
    },
    "boot_menu": {
        "basic": [
            ("left", "left", "text", "Posición X"),
            ("top", "top", "text", "Posición Y"),
            ("width", "width", "text", "Ancho"),
            ("height", "height", "text", "Alto"),
            ("item_font", "item_font", "font", "Fuente de items"),
            ("item_color", "item_color", "color", "Color item"),
            ("selected_item_color", "selected_item_color", "color", "Color item seleccionado"),
            ("item_height", "item_height", "text", "Alto de item"),
            ("item_spacing", "item_spacing", "text", "Espaciado"),
            ("icon_width", "icon_width", "text", "Ancho icono"),
            ("icon_height", "icon_height", "text", "Alto icono"),
        ],
        "advanced": [
            ("item_padding", "item_padding", "text", "Padding de item"),
            ("item_icon_space", "item_icon_space", "text", "Espacio icono-texto"),
            ("menu_pixmap_style", "menu_pixmap_style", "text", "Estilo pixmap menú (ej. boot_menu_*.png)"),
            ("item_pixmap_style", "item_pixmap_style", "text", "Estilo pixmap item"),
            ("selected_item_pixmap_style", "selected_item_pixmap_style", "text", "Estilo pixmap seleccionado"),
            ("scrollbar", "scrollbar", "bool", "Mostrar scrollbar"),
            ("scrollbar_width", "scrollbar_width", "text", "Ancho scrollbar"),
            ("scrollbar_thumb", "scrollbar_thumb", "text", "Thumb scrollbar (ej. slider_*.png)"),
            ("scrollbar_frame", "scrollbar_frame", "text", "Frame scrollbar"),
            ("visible", "visible", "bool", "Visible"),
        ],
    },
    "progress_bar": {
        "basic": [
            ("id", "id", "text", "ID (ej. __timeout__)"),
            ("text", "text", "grubtext", "Texto"),
            ("left", "left", "text", "Posición X"),
            ("top", "top", "text", "Posición Y"),
            ("width", "width", "text", "Ancho"),
            ("height", "height", "text", "Alto"),
            ("font", "font", "font", "Fuente"),
            ("color", "color", "color", "Color"),
            ("text_color", "text_color", "color", "Color texto"),
            ("align", "align", "choice", "Alineación", ["", "left", "center", "right"]),
        ],
        "advanced": [
            ("bar_style", "bar_style", "text", "Estilo barra"),
            ("highlight_style", "highlight_style", "text", "Estilo highlight"),
            ("visible", "visible", "bool", "Visible"),
        ],
    },
}


def _schema_for(kind: str) -> dict[str, list[tuple]]:
    return COMPONENT_SCHEMAS.get(kind, {"basic": [], "advanced": []})


def _all_schema_keys(kind: str) -> set[str]:
    schema = _schema_for(kind)
    keys = set()
    for section in ("basic", "advanced"):
        for spec in schema.get(section, []):
            keys.add(spec[0])
    return keys



class KeyValueEditor(Gtk.Box):
    def __init__(self, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._on_changed = on_changed
        self.store = Gtk.ListStore(str, str)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(True)
        for i, title in enumerate(["Clave", "Valor"]):
            renderer = Gtk.CellRendererText()
            renderer.set_property("editable", True)
            renderer.connect("edited", self._on_edited, i)
            col = Gtk.TreeViewColumn(title, renderer, text=i)
            col.set_resizable(True)
            col.set_expand(i == 1)
            self.tree.append_column(col)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(100)
        scroll.add(self.tree)
        self.pack_start(scroll, True, True, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.pack_start(btns, False, False, 0)
        b_add = Gtk.Button(label="Añadir propiedad")
        b_add.connect("clicked", self._on_add)
        btns.pack_start(b_add, False, False, 0)
        b_del = Gtk.Button(label="Quitar")
        b_del.connect("clicked", self._on_del)
        btns.pack_start(b_del, False, False, 0)
        self.show_all()

    def _emit_changed(self):
        if self._on_changed:
            self._on_changed()

    def _on_edited(self, _renderer, path, new_text, col):
        it = self.store.get_iter(path)
        if it:
            self.store.set_value(it, col, new_text)
            self._emit_changed()

    def _on_add(self, _btn):
        self.store.append(["nueva_propiedad", ""]) 
        self._emit_changed()

    def _on_del(self, _btn):
        sel = self.tree.get_selection()
        model, it = sel.get_selected()
        if it:
            model.remove(it)
            self._emit_changed()

    def set_rows(self, rows: list[tuple[str, str]]):
        self.store.clear()
        for k, v in rows:
            self.store.append([k, v])

    def get_rows(self) -> list[tuple[str, str]]:
        rows = []
        it = self.store.get_iter_first()
        while it:
            k = self.store.get_value(it, 0)
            v = self.store.get_value(it, 1)
            rows.append((k, v))
            it = self.store.iter_next(it)
        return rows

class ThemeEditor(Gtk.Box):
    def __init__(self, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.on_changed = on_changed
        self._loading = False
        self.theme_dir: Path | None = None
        self._selected_abs_index: int | None = None
        self._global_fields: dict[str, object] = {}
        self._detail_fields: dict[str, object] = {}

        self.notebook = Gtk.Notebook()
        self._internal_switch_handler = 0
        self._last_active_page = 0
        self.pack_start(self.notebook, True, True, 0)

        # Visual tab
        visual_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        visual_outer.set_border_width(6)
        self.notebook.append_page(visual_outer, Gtk.Label(label="Visual"))

        # Globals expander
        globals_exp = Gtk.Expander(label="Globales del tema")
        globals_exp.set_expanded(True)
        visual_outer.pack_start(globals_exp, False, False, 0)
        globals_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        globals_box.set_margin_start(8)
        globals_box.set_margin_top(4)
        globals_exp.add(globals_box)
        self._build_globals(globals_box)

        # Elements section
        elem_label = Gtk.Label()
        elem_label.set_markup("<b>Elementos del tema</b>")
        elem_label.set_xalign(0)
        visual_outer.pack_start(elem_label, False, False, 2)

        self._main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self._main_paned.set_position(280)
        visual_outer.pack_start(self._main_paned, True, True, 0)

        # Left: element list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._main_paned.pack1(left, resize=False, shrink=False)

        self.elem_store = Gtk.ListStore(int, str, str)  # abs_index, kind, label
        self.elem_tree = Gtk.TreeView(model=self.elem_store)
        self.elem_tree.set_headers_visible(False)
        renderer = Gtk.CellRendererText()
        col = Gtk.TreeViewColumn("Elemento", renderer, text=2)
        self.elem_tree.append_column(col)
        sel = self.elem_tree.get_selection()
        sel.connect("changed", self._on_element_selected)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.elem_tree)
        left.pack_start(scroll, True, True, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        left.pack_start(btns, False, False, 0)
        for label, cb in [("Añadir", self._on_add_element), ("Duplicar", self._on_duplicate), ("Eliminar", self._on_delete)]:
            b = Gtk.Button(label=label)
            b.connect("clicked", cb)
            btns.pack_start(b, True, True, 0)
        btns2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        left.pack_start(btns2, False, False, 0)
        for label, cb in [("Subir", lambda *_: self._move(-1)), ("Bajar", lambda *_: self._move(1))]:
            b = Gtk.Button(label=label)
            b.connect("clicked", cb)
            btns2.pack_start(b, True, True, 0)

        # Right: detail + preview
        self._right_paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self._right_paned.set_position(320)
        self._main_paned.pack2(self._right_paned, resize=True, shrink=False)

        self._detail_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._right_paned.pack1(self._detail_container, resize=True, shrink=False)

        self.detail_header = Gtk.Label(label="Selecciona un elemento")
        self.detail_header.set_xalign(0)
        self.detail_header.set_markup("<b>Selecciona un elemento</b>")
        self._detail_container.pack_start(self.detail_header, False, False, 0)

        detail_scroll = Gtk.ScrolledWindow()
        detail_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self._detail_container.pack_start(detail_scroll, True, True, 0)
        self.detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.detail_box.set_border_width(6)
        detail_scroll.add(self.detail_box)

        # placeholder
        self._detail_placeholder = Gtk.Label(label="Añade o selecciona un elemento para editar sus parámetros.")
        self._detail_placeholder.set_xalign(0)
        self._detail_placeholder.get_style_context().add_class("dim-label")
        self.detail_box.pack_start(self._detail_placeholder, False, False, 0)

        # Preview panel
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._right_paned.pack2(self.preview_box, resize=True, shrink=False)
        preview_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.preview_box.pack_start(preview_header, False, False, 0)
        pl = Gtk.Label()
        pl.set_markup("<b>Vista previa aproximada</b>")
        pl.set_xalign(0)
        preview_header.pack_start(pl, False, False, 0)
        preview_header.pack_start(Gtk.Label(label="Resolución:"), False, False, 4)
        self._preview_res_combo = Gtk.ComboBoxText()
        for r in ["1920x1080", "1366x768", "1280x720", "1024x768", "800x600"]:
            self._preview_res_combo.append_text(r)
        # Match PreviewPanel's QEMU default so side-by-side comparisons begin
        # at the same GRUB resolution.
        self._preview_res_combo.set_active(3)
        self._preview_res_combo.connect("changed", self._on_preview_res_changed)
        preview_header.pack_start(self._preview_res_combo, False, False, 0)

        preview_header.pack_start(Gtk.Label(label="Ubicación:"), False, False, 6)
        self._preview_mode_combo = Gtk.ComboBoxText()
        for m in ["Abajo", "Derecha", "Ventana separada"]:
            self._preview_mode_combo.append_text(m)
        self._preview_mode_combo.set_active(0)
        self._preview_mode_combo.connect("changed", self._on_preview_mode_changed)
        preview_header.pack_start(self._preview_mode_combo, False, False, 0)

        self._preview_guides_toggle = Gtk.CheckButton(label="Guías de edición")
        self._preview_guides_toggle.set_tooltip_text(
            "Mostrar límites y nombres de los componentes sobre la vista previa"
        )
        self._preview_guides_toggle.set_active(False)
        self._preview_guides_toggle.connect("toggled", self._on_preview_guides_toggled)
        preview_header.pack_start(self._preview_guides_toggle, False, False, 4)

        from .preview_canvas import PreviewCanvas
        self.preview_canvas = PreviewCanvas()
        self.preview_canvas.set_show_guides(self._preview_guides_toggle.get_active())
        self.preview_box.pack_start(self.preview_canvas, True, True, 0)
        self._preview_window = None
        self._preview_mode = "Abajo"
        self._dock_parent = self._right_paned  # where preview_box is docked currently

        # Text tab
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
        hint = Gtk.Label(label="El texto es la fuente de verdad. Los cambios visuales se aplican al texto.")
        hint.set_xalign(0); hint.get_style_context().add_class("dim-label")
        text_box.pack_start(hint, False, False, 0)
        self.notebook.append_page(text_box, Gtk.Label(label="Texto (theme.txt)"))

        self._last_active_page = self.notebook.get_current_page()
        self._internal_switch_handler = self.notebook.connect(
            "switch-page", self._on_tab_switched
        )
        self.show_all()

    def take_editor_pages(self):
        """Detach visual and text pages so the host can place them side-by-side."""
        visual_page = self.notebook.get_nth_page(0)
        text_page = self.notebook.get_nth_page(1)
        if visual_page is None or text_page is None:
            raise RuntimeError("No se pudieron obtener las páginas del editor")
        if self._internal_switch_handler:
            self.notebook.disconnect(self._internal_switch_handler)
            self._internal_switch_handler = 0
        self.notebook.remove_page(1)
        self.notebook.remove_page(0)
        self.remove(self.notebook)
        self._last_active_page = 0
        return visual_page, text_page

    # ---------- Globals ----------
    def _build_globals(self, parent: Gtk.Box) -> None:
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        parent.pack_start(grid, False, False, 0)
        row = 0
        for spec in GLOBAL_FIELDS_BASIC:
            row = self._add_field_row(grid, row, spec, self._global_fields)

        adv = Gtk.Expander(label="Más opciones globales")
        adv.set_expanded(False)
        parent.pack_start(adv, False, False, 2)
        adv_grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        adv_grid.set_margin_start(8)
        adv_grid.set_margin_top(4)
        adv.add(adv_grid)
        row = 0
        for spec in GLOBAL_FIELDS_ADV:
            row = self._add_field_row(adv_grid, row, spec, self._global_fields)

        # extra globals key-value
        extra_exp = Gtk.Expander(label="Otras propiedades globales (clave/valor)")
        extra_exp.set_expanded(False)
        parent.pack_start(extra_exp, False, False, 2)
        self._global_kv = KeyValueEditor(on_changed=self._on_visual_changed)
        extra_exp.add(self._global_kv)

        # Text variables reference
        vars_exp = Gtk.Expander(label="Variables de texto GRUB (referencia)")
        vars_exp.set_expanded(False)
        parent.pack_start(vars_exp, False, False, 2)
        vars_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        vars_box.set_margin_start(8)
        vars_box.set_margin_top(4)
        for var, desc, example in GRUB_TEXT_VARS:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name = Gtk.Label()
            name.set_markup(f"<tt>{_escape_markup(var)}</tt>")
            name.set_xalign(0)
            name.set_size_request(260, -1)
            row.pack_start(name, False, False, 0)
            d = Gtk.Label(label=desc)
            d.set_xalign(0)
            d.get_style_context().add_class("dim-label")
            row.pack_start(d, False, False, 0)
            vars_box.pack_start(row, False, False, 0)
        note = Gtk.Label(label="GRUB reemplaza %d por los segundos restantes. La disponibilidad depende del sistema.")
        note.set_xalign(0)
        note.set_line_wrap(True)
        note.get_style_context().add_class("dim-label")
        vars_box.pack_start(note, False, False, 2)
        vars_exp.add(vars_box)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        parent.pack_start(btn_box, False, False, 2)
        b_apply = Gtk.Button(label="Aplicar globales al texto")
        b_apply.connect("clicked", lambda *_: self.apply_globals_to_text())
        btn_box.pack_start(b_apply, False, False, 0)
        b_reload = Gtk.Button(label="Recargar globales")
        b_reload.connect("clicked", lambda *_: self.refresh_visual_from_text())
        btn_box.pack_start(b_reload, False, False, 0)

    def _add_field_row(self, grid: Gtk.Grid, row: int, spec: tuple, store: dict) -> int:
        key = spec[0]; label = spec[1]; kind = spec[2]; tooltip = spec[3] if len(spec) > 3 else ""
        extra = spec[4] if len(spec) > 4 else None
        lbl = Gtk.Label(label=label)
        lbl.set_xalign(0)
        grid.attach(lbl, 0, row, 1, 1)
        field = self._make_field(kind, tooltip, extra)
        if hasattr(field, "set_hexpand"):
            field.set_hexpand(True)
        grid.attach(field, 1, row, 1, 1)
        store[key] = field
        return row + 1

    def _make_field(self, kind: str, tooltip: str, extra=None):
        if kind == "color":
            return ColorField(tooltip=tooltip, on_changed=self._on_visual_changed)
        if kind == "font":
            f = FontField(tooltip=tooltip, on_changed=self._on_visual_changed)
            f.set_choices(_discover_fonts(self.theme_dir))
            return f
        if kind == "image":
            return ImageField(tooltip=tooltip, on_changed=self._on_visual_changed, theme_dir_getter=lambda: self.theme_dir)
        if kind == "bool":
            return BoolField(label=tooltip, on_changed=self._on_visual_changed)
        if kind == "choice":
            return ChoiceField(extra or [], tooltip=tooltip, on_changed=self._on_visual_changed)
        if kind == "grubtext":
            return TextVarField(tooltip=tooltip, on_changed=self._on_visual_changed)
        # text
        e = Gtk.Entry()
        e.set_placeholder_text(tooltip)
        e.set_tooltip_text(tooltip)
        e.connect("changed", self._on_visual_changed)
        return e

    def _get_field_value(self, store: dict, key: str) -> str:
        field = store.get(key)
        if field is None:
            return ""
        if isinstance(field, Gtk.Entry):
            return field.get_text().strip()
        return field.get_value()

    def _set_field_value(self, store: dict, key: str, value: str) -> None:
        field = store.get(key)
        if field is None:
            return
        if isinstance(field, Gtk.Entry):
            field.set_text(value)
        else:
            field.set_value(value)

    # ---------- Signals ----------
    def _on_buffer_changed(self, _buf):
        if self._loading:
            return
        self._update_preview()
        if self.on_changed:
            self.on_changed()

    def _on_visual_changed(self, *_args):
        if self._loading:
            return
        if self.on_changed:
            self.on_changed()

    def _on_tab_switched(self, _notebook, _page, page_num):
        if self._loading or not hasattr(self, "buffer"):
            return
        previous_page = self._last_active_page
        # Leaving Visual -> apply visual changes to text.
        if previous_page == 0 and page_num != 0:
            self.apply_visual_to_text()
        # Entering Visual -> refresh from text.
        if page_num == 0:
            self.refresh_visual_from_text()
        self._last_active_page = page_num

    def _on_preview_res_changed(self, combo):
        text = combo.get_active_text() or "1920x1080"
        try:
            w, h = text.lower().split("x")
            self.preview_canvas.set_resolution(int(w), int(h))
        except Exception:
            pass

    def _update_preview(self) -> None:
        if not hasattr(self, 'preview_canvas'):
            return
        self.preview_canvas.set_theme(self.theme_dir, self.get_text())
        self.preview_canvas.set_selected(self._selected_abs_index)

    # ---------- Public API ----------
    def set_theme_dir(self, theme_dir: Path | None) -> None:
        self.theme_dir = Path(theme_dir) if theme_dir else None
        self._refresh_font_choices()
        for store in (self._global_fields, self._detail_fields):
            for field in store.values():
                if isinstance(field, ImageField):
                    field._update_preview()
        self._update_preview()

    def _refresh_font_choices(self) -> None:
        choices = _discover_fonts(self.theme_dir)
        for store in (self._global_fields, self._detail_fields):
            for field in store.values():
                if isinstance(field, FontField):
                    field.set_choices(choices)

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
        self._reload_globals_from_text()
        self._reload_element_list(preserve_selection=True)
        self._update_preview()

    def apply_visual_to_text(self) -> None:
        # Apply globals and current selected component
        old = self.get_text()
        text = self._apply_globals_to_text_str(old)
        text = self._apply_detail_to_text_str(text)
        if text != old:
            self._loading = True
            try:
                self.buffer.set_text(text)
            finally:
                self._loading = False
        # Refresh from the resulting text
        self._reload_globals_from_text()
        self._reload_element_list(preserve_selection=True)
        self._update_preview()
        if text != old and self.on_changed:
            self.on_changed()

    # ---------- Globals logic ----------
    def _reload_globals_from_text(self) -> None:
        text = self.get_text()
        self._loading = True
        try:
            known = set()
            for spec in GLOBAL_FIELDS_BASIC + GLOBAL_FIELDS_ADV:
                key = spec[0]
                known.add(key)
                self._set_field_value(self._global_fields, key, theme_model.get_global(text, key) or "")
            # extra globals
            extras = []
            for k, v in theme_model.list_global_keys(text):
                if k not in known:
                    extras.append((k, v))
            if hasattr(self, '_global_kv'):
                self._global_kv.set_rows(extras)
        finally:
            self._loading = False

    def apply_globals_to_text(self) -> None:
        text = self.get_text()
        text = self._apply_globals_to_text_str(text)
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        self._reload_globals_from_text()
        if self.on_changed:
            self.on_changed()

    def _apply_globals_to_text_str(self, text: str) -> str:
        for spec in GLOBAL_FIELDS_BASIC + GLOBAL_FIELDS_ADV:
            key = spec[0]
            val = self._get_field_value(self._global_fields, key)
            # For title-text allow empty; for others skip empty to avoid clutter
            if val == "" and key not in {"title-text"}:
                continue
            text = theme_model.set_global(text, key, val)
        # extra globals
        if hasattr(self, '_global_kv'):
            for k, v in self._global_kv.get_rows():
                if k.strip():
                    text = theme_model.set_global(text, k.strip(), v)
        return text

    # ---------- Element list ----------
    def _reload_element_list(self, preserve_selection: bool = False) -> None:
        prev = self._selected_abs_index if preserve_selection else None
        self._loading = True
        try:
            self.elem_store.clear()
            refs = theme_model.list_components(self.get_text())
            for r in refs:
                self.elem_store.append([r.abs_index, r.kind, f"{r.kind}  —  {r.label}"])
        finally:
            self._loading = False
        # restore selection
        if prev is not None:
            if not self._select_abs_index(prev):
                it = self.elem_store.get_iter_first()
                if it:
                    self.elem_tree.get_selection().select_iter(it)
                else:
                    self._selected_abs_index = None
                    self._build_detail_for_selected()
        else:
            it = self.elem_store.get_iter_first()
            if it:
                self.elem_tree.get_selection().select_iter(it)
            else:
                self._selected_abs_index = None
                self._build_detail_for_selected()
        self._update_preview()

    def _select_abs_index(self, abs_index: int) -> bool:
        it = self.elem_store.get_iter_first()
        while it:
            if self.elem_store.get_value(it, 0) == abs_index:
                self.elem_tree.get_selection().select_iter(it)
                return True
            it = self.elem_store.iter_next(it)
        return False

    def _get_selected_abs_index(self) -> int | None:
        sel = self.elem_tree.get_selection()
        model, it = sel.get_selected()
        if not it:
            return None
        return int(model.get_value(it, 0))

    def _on_element_selected(self, _selection) -> None:
        if self._loading:
            return
        new_abs = self._get_selected_abs_index()
        if new_abs == self._selected_abs_index:
            return
        # Save current detail into text
        if self._selected_abs_index is not None:
            self._apply_current_detail_to_buffer()
        self._selected_abs_index = new_abs
        self._build_detail_for_selected()
        self._update_preview()

    def _apply_current_detail_to_buffer(self) -> None:
        if self._selected_abs_index is None:
            return
        text = self.get_text()
        new_text = self._apply_detail_to_text_str(text, abs_index=self._selected_abs_index)
        if new_text != text:
            self._loading = True
            try:
                # preserve selection index (abs index stays same for in-place prop edits)
                self.buffer.set_text(new_text)
            finally:
                self._loading = False
            self._update_preview()
            if self.on_changed:
                self.on_changed()

    def _clear_detail(self) -> None:
        for child in self.detail_box.get_children():
            self.detail_box.remove(child)
        self._detail_fields = {}

    def _build_detail_for_selected(self) -> None:
        self._clear_detail()
        abs_index = self._selected_abs_index
        if abs_index is None:
            self.detail_header.set_markup("<b>Selecciona un elemento</b>")
            ph = Gtk.Label(label="Añade o selecciona un elemento para editar sus parámetros.")
            ph.set_xalign(0); ph.get_style_context().add_class("dim-label")
            self.detail_box.pack_start(ph, False, False, 0)
            self.detail_box.show_all()
            return
        ref = theme_model.get_component_by_abs_index(self.get_text(), abs_index)
        if not ref:
            self.detail_header.set_markup("<b>Elemento no encontrado</b>")
            self.detail_box.show_all()
            return
        self.detail_header.set_markup(f"<b>{_escape_markup(ref.kind)}</b>  <span foreground='#666'>({ _escape_markup(ref.label) })</span>")

        schema = _schema_for(ref.kind)
        known_keys = _all_schema_keys(ref.kind)
        prop_map = theme_model.get_component_prop_map(ref)

        # Basic
        basic = schema.get("basic", [])
        if basic:
            frame_lbl = Gtk.Label(); frame_lbl.set_markup("<b>Básico</b>"); frame_lbl.set_xalign(0)
            self.detail_box.pack_start(frame_lbl, False, False, 0)
            grid = Gtk.Grid(column_spacing=8, row_spacing=6)
            self.detail_box.pack_start(grid, False, False, 0)
            row = 0
            for spec in basic:
                row = self._add_field_row(grid, row, spec, self._detail_fields)

        # Advanced
        adv_specs = schema.get("advanced", [])
        if adv_specs:
            exp = Gtk.Expander(label="Avanzado")
            exp.set_expanded(False)
            self.detail_box.pack_start(exp, False, False, 2)
            grid2 = Gtk.Grid(column_spacing=8, row_spacing=6)
            grid2.set_margin_start(8); grid2.set_margin_top(4)
            exp.add(grid2)
            row = 0
            for spec in adv_specs:
                row = self._add_field_row(grid2, row, spec, self._detail_fields)

        # Extra properties (all unknown / not in schema)
        extras = [(k, v) for k, v in ref.properties if k not in known_keys]
        extra_exp = Gtk.Expander(label="Otras propiedades del bloque (clave/valor)")
        extra_exp.set_expanded(bool(extras) or (not basic and not adv_specs))
        self.detail_box.pack_start(extra_exp, False, False, 2)
        self._detail_kv = KeyValueEditor(on_changed=self._on_visual_changed)
        self._detail_kv.set_rows(extras)
        extra_exp.add(self._detail_kv)

        # Apply button
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.detail_box.pack_start(btn_box, False, False, 4)
        b_apply = Gtk.Button(label="Aplicar cambios del elemento")
        b_apply.connect("clicked", lambda *_: self._apply_current_detail_to_buffer())
        btn_box.pack_start(b_apply, False, False, 0)
        b_reload = Gtk.Button(label="Recargar elemento")
        b_reload.connect("clicked", lambda *_: self._build_detail_for_selected())
        btn_box.pack_start(b_reload, False, False, 0)

        # Fill values
        self._loading = True
        try:
            for spec in basic + adv_specs:
                key = spec[0]
                self._set_field_value(self._detail_fields, key, prop_map.get(key, ""))
        finally:
            self._loading = False

        # refresh font choices for new fields
        self._refresh_font_choices()
        self.detail_box.show_all()

    def _apply_detail_to_text_str(self, text: str, abs_index: int | None = None) -> str:
        if abs_index is None:
            abs_index = self._selected_abs_index
        if abs_index is None:
            return text
        ref = theme_model.get_component_by_abs_index(text, abs_index)
        if not ref:
            return text
        kind = ref.kind
        schema = _schema_for(kind)
        specs = schema.get("basic", []) + schema.get("advanced", [])
        known_keys = _all_schema_keys(kind)

        # Apply known fields
        for spec in specs:
            key = spec[0]
            val = self._get_field_value(self._detail_fields, key)
            existed = any(k == key for k, _ in ref.properties)
            # For bool/choice empty means maybe unset; for text we skip empty? keep empty only if it existed.
            if val == "" and key not in {"text"}:
                if not existed:
                    continue
                # For non-text fields, don't write empty unless it's meaningful
                if spec[2] not in ("text",):
                    continue
            # Do not silently inject 'visible = false' (or other unchecked bools)
            # into blocks that never declared them: GRUB treats absent visible as true.
            if spec[2] == "bool" and not existed and val == "false":
                continue
            text = theme_model.set_component_property_by_abs(text, abs_index, key, val)
            # refresh ref index not needed (same abs index), but properties shifted; re-fetch
            ref2 = theme_model.get_component_by_abs_index(text, abs_index)
            if ref2:
                ref = ref2

        # Apply extra kv rows (unknown keys)
        if hasattr(self, '_detail_kv') and self._detail_kv is not None:
            for k, v in self._detail_kv.get_rows():
                k = k.strip()
                if not k or k in known_keys:
                    continue
                text = theme_model.set_component_property_by_abs(text, abs_index, k, v)
        return text

    # ---------- Element actions ----------
    def _on_add_element(self, _btn):
        menu = Gtk.Menu()
        for kind in ["label", "image", "boot_menu", "progress_bar", "hbox", "vbox", "canvas"]:
            item = Gtk.MenuItem(label=kind)
            item.connect("activate", lambda _i, k=kind: self._add_element(k))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(None)

    def _add_element(self, kind: str) -> None:
        # apply current detail first
        if self._selected_abs_index is not None:
            self._apply_current_detail_to_buffer()
        text = self.get_text()
        after = self._selected_abs_index
        new_text = theme_model.insert_component(text, kind, after_abs_index=after)
        self._loading = True
        try:
            self.buffer.set_text(new_text)
        finally:
            self._loading = False
        self._reload_element_list(preserve_selection=False)
        # select the newly inserted one (after 'after')
        refs = theme_model.list_components(self.get_text())
        if refs:
            if after is None:
                self._select_abs_index(refs[-1].abs_index)
            else:
                # find element right after previous position
                for r in refs:
                    if r.abs_index == after + 1:
                        self._select_abs_index(r.abs_index)
                        break
                else:
                    self._select_abs_index(refs[-1].abs_index)
        if self.on_changed:
            self.on_changed()

    def _on_delete(self, _btn):
        abs_index = self._get_selected_abs_index()
        if abs_index is None:
            return
        ref = theme_model.get_component_by_abs_index(self.get_text(), abs_index)
        if not ref:
            return
        # confirm
        parent = self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None
        dlg = Gtk.MessageDialog(transient_for=parent, flags=0, message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.OK_CANCEL, text="Eliminar elemento")
        dlg.format_secondary_text(f"¿Eliminar '{ref.label}' ({ref.kind})?")
        resp = dlg.run(); dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        text = theme_model.delete_component_by_abs_index(self.get_text(), abs_index)
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        self._selected_abs_index = None
        self._reload_element_list(preserve_selection=False)
        if self.on_changed:
            self.on_changed()

    def _on_duplicate(self, _btn):
        abs_index = self._get_selected_abs_index()
        if abs_index is None:
            return
        if self._selected_abs_index is not None:
            self._apply_current_detail_to_buffer()
        ref = theme_model.get_component_by_abs_index(self.get_text(), abs_index)
        if not ref:
            return
        # duplicate by inserting same props
        props = list(ref.properties)
        text = theme_model.insert_component(self.get_text(), ref.kind, after_abs_index=abs_index, template_props=[(k, theme_model._strip_quotes(v)) for k, v in props])
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        self._reload_element_list(preserve_selection=False)
        self._select_abs_index(abs_index + 1)
        if self.on_changed:
            self.on_changed()

    def _move(self, direction: int) -> None:
        abs_index = self._get_selected_abs_index()
        if abs_index is None:
            return
        if self._selected_abs_index is not None:
            self._apply_current_detail_to_buffer()
        text = theme_model.move_component(self.get_text(), abs_index, direction)
        if text == self.get_text():
            return
        self._loading = True
        try:
            self.buffer.set_text(text)
        finally:
            self._loading = False
        # after move, abs indices changed; reload and select by position
        # easiest: compute new abs index by finding same ref kind/props is hard; instead select neighbor
        self._reload_element_list(preserve_selection=False)
        # We know direction: new abs index is abs_index+direction in new ordering
        self._select_abs_index(abs_index + direction)
        if self.on_changed:
            self.on_changed()

    def _on_preview_mode_changed(self, combo):
        mode = combo.get_active_text() or "Abajo"
        self._set_preview_mode(mode)

    def _on_preview_guides_toggled(self, toggle):
        if hasattr(self, "preview_canvas"):
            self.preview_canvas.set_show_guides(toggle.get_active())

    def _detach_preview(self):
        parent = self.preview_box.get_parent()
        if parent:
            parent.remove(self.preview_box)

    def _detach_detail(self):
        parent = self._detail_container.get_parent()
        if parent:
            parent.remove(self._detail_container)

    def _set_preview_mode(self, mode: str):
        if mode == self._preview_mode:
            # still ensure sync
            return
        # Always normalize to bottom layout first (simplifies transitions)
        self._normalize_to_bottom_base()
        self._preview_mode = mode

        if mode == "Ventana separada":
            # remove preview from dock
            self._detach_preview()
            if self._preview_window is None:
                win = Gtk.Window(title="Vista previa — GRUB Theme Editor")
                win.set_default_size(960, 600)
                win.connect("delete-event", self._on_preview_window_close)
                self._preview_window = win
            # avoid "already has parent" issues
            if self.preview_box.get_parent() is None:
                self._preview_window.add(self.preview_box)
            self._preview_window.show_all()
            self._preview_window.present()
            # detail stays in right_paned (bottom base already set)
            self._right_paned.show_all()
            return

        # close/hide window
        if self._preview_window is not None:
            try:
                if self.preview_box.get_parent() == self._preview_window:
                    self._preview_window.remove(self.preview_box)
            except Exception:
                pass
            self._preview_window.hide()

        if mode == "Derecha":
            # detail goes left, preview goes right in a horizontal paned inside right_paned
            self._detach_detail()
            self._detach_preview()
            # clear right_paned
            for child in list(self._right_paned.get_children()):
                self._right_paned.remove(child)
            hpaned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
            hpaned.set_position(480)
            hpaned.pack1(self._detail_container, resize=True, shrink=False)
            hpaned.pack2(self.preview_box, resize=True, shrink=False)
            self._right_paned.pack1(hpaned, resize=True, shrink=False)
            hpaned.show_all()
            self._right_paned.show_all()
            return

        # Abajo (default)
        self._restore_bottom_layout()

    def _normalize_to_bottom_base(self):
        # Ensure preview is not in external window and detail/preview are back in right_paned vertical split
        if self._preview_window is not None:
            try:
                if self.preview_box.get_parent() == self._preview_window:
                    self._preview_window.remove(self.preview_box)
            except Exception:
                pass
            self._preview_window.hide()
        self._restore_bottom_layout()

    def _restore_bottom_layout(self):
        # Remove everything from right_paned and rebuild vertical layout
        for child in list(self._right_paned.get_children()):
            self._right_paned.remove(child)
        parent = self._detail_container.get_parent()
        if parent is not None and parent != self._right_paned:
            parent.remove(self._detail_container)
        parent = self.preview_box.get_parent()
        if parent is not None and parent != self._right_paned:
            parent.remove(self.preview_box)

        if self._detail_container.get_parent() is None:
            self._right_paned.pack1(self._detail_container, resize=True, shrink=False)
        if self.preview_box.get_parent() is None:
            self._right_paned.pack2(self.preview_box, resize=True, shrink=False)
        self._detail_container.show_all()
        self.preview_box.show_all()
        self._right_paned.show_all()

    def _ensure_detail_in_right_paned(self):
        parent = self._detail_container.get_parent()
        if parent == self._right_paned:
            return
        if parent is not None:
            parent.remove(self._detail_container)

    def _restore_bottom_layout(self):
        # Remove everything from right_paned and rebuild vertical layout
        for child in list(self._right_paned.get_children()):
            # detach but keep detail_container and preview_box references safe
            self._right_paned.remove(child)
        # if detail_container is inside some other paned, detach
        parent = self._detail_container.get_parent()
        if parent is not None and parent != self._right_paned:
            parent.remove(self._detail_container)
        parent = self.preview_box.get_parent()
        if parent is not None and parent != self._right_paned:
            parent.remove(self.preview_box)

        self._right_paned.pack1(self._detail_container, resize=True, shrink=False)
        self._right_paned.pack2(self.preview_box, resize=True, shrink=False)
        self._detail_container.show_all()
        self.preview_box.show_all()
        self._right_paned.show_all()

    def _on_preview_window_close(self, _win, _event):
        # Re-dock to bottom
        if self._preview_window is not None:
            try:
                if self.preview_box.get_parent() == self._preview_window:
                    self._preview_window.remove(self.preview_box)
            except Exception:
                pass
            self._preview_window.hide()
        self._preview_mode = "Abajo"
        # sync combo without recursion
        if hasattr(self, '_preview_mode_combo'):
            self._preview_mode_combo.handler_block_by_func(self._on_preview_mode_changed)
            # set active 0 (Abajo)
            self._preview_mode_combo.set_active(0)
            self._preview_mode_combo.handler_unblock_by_func(self._on_preview_mode_changed)
        self._restore_bottom_layout()
        return True  # prevent destroy, just hide
