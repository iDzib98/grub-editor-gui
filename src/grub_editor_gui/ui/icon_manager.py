"""Graphical icon manager for GRUB themes."""
from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GdkPixbuf  # noqa: E402

from ..core import icon_manager
from .dialogs import show_error, show_info, confirm


class IconManagerPanel(Gtk.Box):
    def __init__(self, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.theme_dir: Path | None = None
        self.entries: list[dict[str, str]] = []
        self.on_changed = on_changed
        self._current: icon_manager.IconInfo | None = None
        self._build()

    def _build(self) -> None:
        self.set_border_width(8)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label()
        lbl.set_markup("<b>Gestor de iconos</b>")
        lbl.set_xalign(0)
        header.pack_start(lbl, False, False, 0)
        note = Gtk.Label(label="GRUB usa icons/<clase>.png para cada entrada de arranque (fallback: unknown.png)")
        note.set_xalign(0)
        note.get_style_context().add_class("dim-label")
        header.pack_start(note, False, False, 8)
        self.pack_start(header, False, False, 0)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        b_add = Gtk.Button(label="Agregar icono…")
        b_add.connect("clicked", lambda *_: self._on_add())
        toolbar.pack_start(b_add, False, False, 0)

        b_default = Gtk.Button(label="Usar como icono por defecto")
        b_default.set_tooltip_text("Copia el icono seleccionado a icons/unknown.png")
        b_default.connect("clicked", lambda *_: self._on_set_default())
        toolbar.pack_start(b_default, False, False, 0)

        b_rename = Gtk.Button(label="Renombrar…")
        b_rename.connect("clicked", lambda *_: self._on_rename())
        toolbar.pack_start(b_rename, False, False, 0)

        b_delete = Gtk.Button(label="Eliminar")
        b_delete.connect("clicked", lambda *_: self._on_delete())
        toolbar.pack_start(b_delete, False, False, 0)

        toolbar.pack_start(Gtk.Label(label="Tamaño:"), False, False, 6)
        self.size_spin = Gtk.SpinButton.new_with_range(16, 128, 8)
        self.size_spin.set_value(icon_manager.DEFAULT_ICON_SIZE)
        toolbar.pack_start(self.size_spin, False, False, 0)
        self.pack_start(toolbar, False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(360)
        self.pack_start(paned, True, True, 0)

        # Left: thumbnail gallery
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.icon_store = Gtk.ListStore(GdkPixbuf.Pixbuf, str)  # thumb, name
        self.icon_view = Gtk.IconView(model=self.icon_store)
        self.icon_view.set_pixbuf_column(0)
        self.icon_view.set_text_column(1)
        self.icon_view.set_item_width(88)
        self.icon_view.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.icon_view.connect("selection-changed", self._on_selection_changed)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.icon_view)
        left.pack_start(scroll, True, True, 0)
        paned.pack1(left, resize=True, shrink=False)

        # Right: details
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_border_width(6)
        self.preview_img = Gtk.Image()
        self.preview_img.set_size_request(160, 160)
        right.pack_start(self.preview_img, False, False, 0)
        self.name_label = Gtk.Label(label="Selecciona un icono")
        self.name_label.set_xalign(0)
        right.pack_start(self.name_label, False, False, 0)
        self.using_label = Gtk.Label(label="")
        self.using_label.set_xalign(0)
        self.using_label.set_line_wrap(True)
        right.pack_start(self.using_label, False, False, 0)
        paned.pack2(right, resize=True, shrink=False)

        self.show_all()

    def set_theme_dir(self, theme_dir: Path | None) -> None:
        self.theme_dir = Path(theme_dir) if theme_dir else None
        self.refresh()

    def set_entries(self, entries: list[dict[str, str]] | None) -> None:
        self.entries = list(entries or [])
        self._update_using_label()

    def refresh(self) -> None:
        self.icon_store.clear()
        self._current = None
        self.preview_img.clear()
        if self.theme_dir and icon_manager.icons_dir(self.theme_dir).is_dir():
            for info in icon_manager.list_icons(self.theme_dir):
                try:
                    thumb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(info.path), 64, 64, True)
                except Exception:
                    continue
                self.icon_store.append([thumb, info.name])
        count = len(self.icon_store)
        self.name_label.set_text(f"{count} icono(s) en icons/" if self.theme_dir else "Abre un tema para ver sus iconos")
        self._update_using_label()
        if count:
            self.icon_view.select_path(Gtk.TreePath.new_first())

    def _selected_name(self) -> str | None:
        items = self.icon_view.get_selected_items()
        if not items:
            return None
        it = self.icon_store.get_iter(items[0])
        return self.icon_store.get_value(it, 1)

    def _on_selection_changed(self, _view) -> None:
        name = self._selected_name()
        if not name or not self.theme_dir:
            self._current = None
            self.preview_img.clear()
            self._update_using_label()
            return
        p = icon_manager.icons_dir(self.theme_dir) / f"{name}.png"
        self._current = icon_manager.IconInfo(name, p, f"icons/{name}.png", 0, 0)
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), 160, 160, True)
            self.preview_img.set_from_pixbuf(pix)
        except Exception:
            self.preview_img.clear()
        self.name_label.set_text(f"icons/{name}.png")
        self._update_using_label()

    def _update_using_label(self) -> None:
        name = self._current.name if self._current else None
        if not name:
            self.using_label.set_text("")
            return
        used = [e.get("title", "") for e in self.entries if e.get("class", "").lower() == name.lower()]
        if used:
            self.using_label.set_text("Entradas que usarán este icono:\n• " + "\n• ".join(used[:8]))
        else:
            self.using_label.set_text("Ninguna entrada cargada usa '--class " + name + "' actualmente.")

    def _notify(self) -> None:
        self.refresh()
        if self.on_changed:
            self.on_changed()

    def _prompt_text(self, title: str, label: str, default: str = "") -> str | None:
        dlg = Gtk.Dialog(title=title, transient_for=self.get_toplevel(), flags=0)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OK, Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_spacing(6)
        box.set_border_width(10)
        box.add(Gtk.Label(label=label, xalign=0))
        entry = Gtk.Entry()
        entry.set_text(default)
        entry.set_activates_default(True)
        box.add(entry)
        dlg.set_default_response(Gtk.ResponseType.OK)
        box.show_all()
        resp = dlg.run()
        value = entry.get_text()
        dlg.destroy()
        return value if resp == Gtk.ResponseType.OK else None

    def _on_add(self):
        if not self.theme_dir:
            show_error(self.get_toplevel(), "Sin tema", "Abre un tema primero.")
            return
        chooser = Gtk.FileChooserDialog(
            title="Importar icono (PNG, SVG, JPG…)",
            parent=self.get_toplevel(),
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        resp = chooser.run()
        src = chooser.get_filename()
        chooser.destroy()
        if resp != Gtk.ResponseType.OK or not src:
            return
        default_cls = Path(src).stem.lower()
        cls = self._prompt_text("Clase GRUB del icono", "Nombre del archivo (sin .png) — debe coincidir con --class de la entrada:", default_cls)
        if not cls:
            return
        try:
            cls = icon_manager.sanitize_class(cls)
        except ValueError as e:
            show_error(self.get_toplevel(), "Nombre inválido", str(e))
            return
        target = icon_manager.icons_dir(self.theme_dir) / f"{cls}.png"
        if target.exists() and not confirm(
            self.get_toplevel(), "Sobrescribir icono", f"Ya existe icons/{cls}.png. ¿Reemplazarlo?", ok_label="Reemplazar"
        ):
            return
        try:
            dest = icon_manager.add_icon(self.theme_dir, src, cls, size=int(self.size_spin.get_value()), overwrite=True)
            self._notify()
            show_info(self.get_toplevel(), "Icono agregado", f"Guardado en: {dest}")
        except Exception as e:
            show_error(self.get_toplevel(), "No se pudo agregar el icono", str(e))

    def _on_set_default(self):
        if not self.theme_dir or not self._current:
            show_error(self.get_toplevel(), "Sin icono", "Selecciona un icono primero.")
            return
        try:
            dest = icon_manager.set_default_icon(self.theme_dir, self._current.path)
            self._notify()
            show_info(self.get_toplevel(), "Icono por defecto", f"Establecido: {dest}")
        except Exception as e:
            show_error(self.get_toplevel(), "Error", str(e))

    def _on_rename(self):
        if not self.theme_dir or not self._current:
            show_error(self.get_toplevel(), "Sin icono", "Selecciona un icono primero.")
            return
        new = self._prompt_text("Renombrar icono", "Nueva clase GRUB (sin .png):", self._current.name)
        if not new or new == self._current.name:
            return
        try:
            icon_manager.rename_icon(self.theme_dir, self._current.name, new)
            self._notify()
        except Exception as e:
            show_error(self.get_toplevel(), "No se pudo renombrar", str(e))

    def _on_delete(self):
        if not self.theme_dir or not self._current:
            show_error(self.get_toplevel(), "Sin icono", "Selecciona un icono primero.")
            return
        if not confirm(self.get_toplevel(), "Eliminar icono", f"¿Eliminar icons/{self._current.name}.png?"):
            return
        try:
            icon_manager.delete_icon(self.theme_dir, self._current.name)
            self._notify()
        except Exception as e:
            show_error(self.get_toplevel(), "No se pudo eliminar", str(e))
