from __future__ import annotations

from html import escape
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GdkPixbuf  # noqa: E402

from ..core import plymouth
from ..core.installer_service import can_use_pkexec
from .dialogs import show_error


class PlymouthPanel(Gtk.Box):
    def __init__(self, on_apply):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.on_apply = on_apply
        self.themes: dict[str, plymouth.PlymouthTheme] = {}
        self.set_border_width(10)

        intro = Gtk.Label(
            label=(
                "Selecciona un tema Plymouth para el splash de arranque. "
                "Puedes crear una copia personalizable basada en “Joy”; "
                "los temas originales no se modifican."
            ),
            xalign=0,
        )
        intro.set_line_wrap(True)
        self.pack_start(intro, False, False, 0)

        self.current_label = Gtk.Label(label="Tema activo: desconocido", xalign=0)
        self.pack_start(self.current_label, False, False, 0)

        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_position(300)
        self.pack_start(body, True, True, 0)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.pack1(left, resize=False, shrink=False)
        self.store = Gtk.ListStore(str, str, str)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(False)
        renderer = Gtk.CellRendererText()
        self.tree.append_column(Gtk.TreeViewColumn("Tema", renderer, text=1))
        self.tree.get_selection().connect("changed", self._on_selected)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.tree)
        left.pack_start(scroll, True, True, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_border_width(8)
        body.pack2(right, resize=True, shrink=False)
        self.title_label = Gtk.Label(label="Selecciona un tema", xalign=0)
        self.title_label.set_markup("<b>Selecciona un tema</b>")
        right.pack_start(self.title_label, False, False, 0)
        self.description_label = Gtk.Label(label="", xalign=0)
        self.description_label.set_line_wrap(True)
        right.pack_start(self.description_label, False, False, 0)

        previews = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        right.pack_start(previews, True, True, 0)
        self.preview = Gtk.Image()
        self.preview.set_size_request(400, 280)
        self.preview.set_tooltip_text("Fondo detectado")
        previews.pack_start(self.preview, True, True, 0)
        self.logo_preview = Gtk.Image()
        self.logo_preview.set_size_request(140, 180)
        self.logo_preview.set_tooltip_text("Logo detectado")
        previews.pack_start(self.logo_preview, False, False, 0)
        self.assets_label = Gtk.Label(label="", xalign=0)
        self.assets_label.set_line_wrap(True)
        self.assets_label.get_style_context().add_class("dim-label")
        right.pack_start(self.assets_label, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.pack_start(actions, False, False, 0)
        refresh = Gtk.Button(label="Actualizar lista")
        refresh.connect("clicked", lambda *_: self.refresh())
        actions.pack_start(refresh, False, False, 0)
        custom = Gtk.Button(label="Crear copia personalizable…")
        custom.connect("clicked", self._create_custom)
        actions.pack_start(custom, False, False, 0)
        spacer = Gtk.Label()
        spacer.set_hexpand(True)
        actions.pack_start(spacer, True, True, 0)
        self.apply_button = Gtk.Button(label="Aplicar y regenerar initramfs…")
        self.apply_button.get_style_context().add_class("suggested-action")
        self.apply_button.connect("clicked", self._apply_selected)
        actions.pack_start(self.apply_button, False, False, 0)

        if not can_use_pkexec():
            self.apply_button.set_sensitive(False)
            self.apply_button.set_tooltip_text("Se necesita pkexec para aplicar cambios.")
        self.refresh()
        self.show_all()

    def refresh(self, selected_name: str | None = None) -> None:
        self.store.clear()
        self.themes.clear()
        current = plymouth.get_current_theme()
        self.current_label.set_text(f"Tema activo: {current or 'desconocido'}")
        selected_index = -1
        for theme in plymouth.list_themes():
            self.themes[theme.name] = theme
            self.store.append([theme.name, f"{theme.title}  ({theme.name})", theme.description])
            if theme.name == (selected_name or current):
                selected_index = self.store.iter_n_children(None) - 1
        if selected_index < 0 and self.store.iter_n_children(None):
            selected_index = 0
        if selected_index >= 0:
            self.tree.get_selection().select_path(Gtk.TreePath.new_from_indices([selected_index]))
        elif not self.themes:
            self.title_label.set_text("No se encontraron temas Plymouth")
            self.description_label.set_text(
                f"No hay descriptores .plymouth en {plymouth.THEMES_DIR}."
            )
            self.preview.clear()
            self.logo_preview.clear()
            self.assets_label.set_text("")

    def _on_selected(self, selection) -> None:
        model, itr = selection.get_selected()
        if itr is None:
            return
        theme = self.themes.get(model.get_value(itr, 0))
        if theme is None:
            return
        self.title_label.set_markup(f"<b>{escape(theme.title)}</b> — {escape(theme.name)}")
        self.description_label.set_text(theme.description or "Sin descripción.")
        background = theme.preview_background
        logo = theme.preview_logo
        self._show_preview(background, logo)
        labels = []
        if background:
            labels.append(f"Fondo detectado: {background.name}")
        if logo:
            labels.append(f"Logo detectado: {logo.name}")
        self.assets_label.set_text(" · ".join(labels) if labels else "No se detectaron imágenes de vista previa.")

    def _show_preview(self, background: Path | None, logo: Path | None) -> None:
        self._set_image(self.preview, background, 400, 280)
        self._set_image(self.logo_preview, logo, 140, 180)

    @staticmethod
    def _set_image(widget, path: Path | None, width: int, height: int) -> None:
        if path is None:
            widget.clear()
            return
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(path), width, height, True
            )
            widget.set_from_pixbuf(pixbuf)
        except Exception:
            widget.clear()

    def _choose_png(self, title: str) -> str | None:
        chooser = Gtk.FileChooserDialog(
            title=title, parent=self.get_toplevel(), action=Gtk.FileChooserAction.OPEN
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        png_filter = Gtk.FileFilter()
        png_filter.set_name("Imágenes PNG")
        png_filter.add_mime_type("image/png")
        png_filter.add_pattern("*.png")
        chooser.add_filter(png_filter)
        response = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        return filename if response == Gtk.ResponseType.OK else None

    def _create_custom(self, *_args) -> None:
        dialog = Gtk.Dialog(
            title="Crear tema Plymouth personalizado",
            transient_for=self.get_toplevel(),
            flags=0,
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Crear copia", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_spacing(8)
        content.set_border_width(10)
        content.add(Gtk.Label(
            label="El tema Joy se copiará a tu carpeta de usuario. Selecciona imágenes PNG:",
            xalign=0,
        ))
        name_entry = Gtk.Entry()
        name_entry.set_text("mi-tema-plymouth")
        name_entry.set_placeholder_text("Nombre (letras, números, punto, guion o guion bajo)")
        content.add(name_entry)

        selected: dict[str, str | None] = {"background": None, "logo": None}
        for key, label in (("background", "Elegir fondo PNG…"), ("logo", "Elegir logo PNG…")):
            button = Gtk.Button(label=label)
            button.connect("clicked", self._choose_custom_image, key, selected, label)
            content.add(button)
        content.show_all()
        response = dialog.run()
        name = name_entry.get_text().strip()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        if not selected["background"] or not selected["logo"]:
            show_error(self.get_toplevel(), "Faltan imágenes", "Selecciona un fondo y un logo PNG.")
            return
        try:
            destination = plymouth.create_custom_theme(
                name,
                selected["background"],
                selected["logo"],
            )
        except Exception as exc:
            show_error(self.get_toplevel(), "No se pudo crear el tema", str(exc))
            return
        self.refresh(selected_name=destination.name)

    def _choose_custom_image(self, button, key, selected, label) -> None:
        filename = self._choose_png(label)
        if filename:
            selected[key] = filename
            button.set_label(f"{label[:-1]}: {Path(filename).name}")

    def _apply_selected(self, *_args) -> None:
        selection = self.tree.get_selection()
        model, itr = selection.get_selected()
        if itr is None:
            show_error(self.get_toplevel(), "Sin tema", "Selecciona un tema Plymouth.")
            return
        theme = self.themes[model.get_value(itr, 0)]
        source = theme.directory if theme.directory.parent != plymouth.THEMES_DIR else None
        self.on_apply(theme.name, source, theme.title)
