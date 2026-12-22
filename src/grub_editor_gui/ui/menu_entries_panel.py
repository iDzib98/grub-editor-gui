"""Graphical editor for the GRUB menu entry list (/etc/grub.d generator state)."""
from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib  # noqa: E402

from ..core import grub_config, grub_entries, installer_service
from .dialogs import show_error, show_info, confirm


class MenuEntriesPanel(Gtk.Box):
    def __init__(self, on_entries_changed=None, on_status=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.entries: list[grub_entries.GrubEntry] = []
        self.on_entries_changed = on_entries_changed
        self.on_status = on_status
        self._last_selected_idx: int | None = None
        self._build()
        self.reload_from_system()

    def _status(self, msg: str) -> None:
        if self.on_status:
            self.on_status(msg)

    def _build(self) -> None:
        self.set_border_width(8)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label()
        lbl.set_markup("<b>Lista de sistemas (entradas GRUB)</b>")
        lbl.set_xalign(0)
        header.pack_start(lbl, False, False, 0)
        note = Gtk.Label(label="Se aplica vía /etc/grub.d/45_grub_editor_gui + update-grub (nunca se edita grub.cfg a mano)")
        note.set_xalign(0)
        note.get_style_context().add_class("dim-label")
        header.pack_start(note, False, False, 8)
        self.pack_start(header, False, False, 0)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for text, cb in (
            ("Recargar del sistema", lambda *_: self.reload_from_system()),
            ("Agregar entrada…", lambda *_: self._on_add()),
            ("Eliminar", lambda *_: self._on_delete()),
            ("Subir", lambda *_: self._on_move(-1)),
            ("Bajar", lambda *_: self._on_move(1)),
            ("Aplicar al sistema…", lambda *_: self._on_apply()),
            ("Restaurar generadores…", lambda *_: self._on_restore()),
        ):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            toolbar.pack_start(b, False, False, 0)
        self.pack_start(toolbar, False, False, 0)

        # Settings row
        settings = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.default_entry = self._setting_entry(settings, "Por defecto:", "GRUB_DEFAULT", 90)
        self.timeout_entry = self._setting_entry(settings, "Timeout (s):", "GRUB_TIMEOUT", 60)
        self.distributor_entry = self._setting_entry(settings, "Distribuidor:", "GRUB_DISTRIBUTOR", 140)
        self.submenu_check = Gtk.CheckButton(label="Sin submenú")
        self.submenu_check.set_tooltip_text("GRUB_DISABLE_SUBMENU=true aplana 'Opciones avanzadas'")
        settings.pack_start(self.submenu_check, False, False, 0)
        self.pack_start(settings, False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        paned.set_position(260)
        self.pack_start(paned, True, True, 0)

        # Entry list
        self.store = Gtk.ListStore(int, str, str, str)  # index, title, class, id
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(True)
        self.tree.get_selection().connect("changed", self._on_selected)
        for col_num, title, editable in ((1, "Título", True), (2, "Clase / icono", True), (3, "ID", False)):
            rend = Gtk.CellRendererText()
            rend.set_property("editable", editable)
            rend.connect("edited", self._on_cell_edited, col_num)
            col = Gtk.TreeViewColumn(title, rend, text=col_num)
            col.set_resizable(True)
            col.set_expand(col_num == 1)
            self.tree.append_column(col)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.tree)
        paned.pack1(scroll, resize=True, shrink=False)

        # Body editor + log
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        body_lbl = Gtk.Label(label="Cuerpo de la entrada seleccionada (comandos GRUB)")
        body_lbl.set_xalign(0)
        bottom.pack_start(body_lbl, False, False, 0)
        self.body_view = Gtk.TextView()
        self.body_view.set_monospace(True)
        self.body_view.set_wrap_mode(Gtk.WrapMode.NONE)
        body_scroll = Gtk.ScrolledWindow()
        body_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        body_scroll.add(self.body_view)
        bottom.pack_start(body_scroll, True, True, 0)

        log_lbl = Gtk.Label(label="Salida de update-grub / helper")
        log_lbl.set_xalign(0)
        bottom.pack_start(log_lbl, False, False, 0)
        self.log_view = Gtk.TextView()
        self.log_view.set_monospace(True)
        self.log_view.set_editable(False)
        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_min_content_height(70)
        log_scroll.add(self.log_view)
        bottom.pack_start(log_scroll, False, False, 0)
        paned.pack2(bottom, resize=True, shrink=False)

        self.show_all()

    def _setting_entry(self, parent: Gtk.Box, label: str, key: str, width: int) -> Gtk.Entry:
        parent.pack_start(Gtk.Label(label=label), False, False, 0)
        e = Gtk.Entry()
        e.set_width_chars(max(6, width // 8))
        e.set_tooltip_text(f"Valor de {key} en /etc/default/grub")
        parent.pack_start(e, False, False, 0)
        return e

    # ---------- Loading ----------
    def reload_from_system(self) -> None:
        try:
            cfg = Path(grub_entries.GRUB_CFG)
            text = cfg.read_text(encoding="utf-8", errors="replace") if cfg.is_file() else ""
        except PermissionError:
            text = ""

        if text:
            self._load_text(text, source="grub.cfg")
            return

        # Need elevated copy
        self._status("Leyendo /boot/grub/grub.cfg con pkexec…")
        def worker():
            content, err = installer_service.read_grub_cfg(
                on_line=lambda line: GLib.idle_add(self._append_log, line)
            )
            if err:
                GLib.idle_add(self._on_read_error, err)
            else:
                GLib.idle_add(self._load_text, content or "", "grub.cfg")
        threading.Thread(target=worker, daemon=True).start()

    def _on_read_error(self, err: str) -> None:
        self._append_log(f"\n[Error al leer grub.cfg] {err}\n")
        show_error(self.get_toplevel(), "No se pudo leer la lista de sistemas", err)
        self._status("No se pudo leer la lista de sistemas.")

    def _load_text(self, text: str, source: str = "") -> None:
        state = grub_entries.load_state()
        if state is not None:
            self.entries = grub_entries.entries_from_state(state)
            source = "estado del editor"
        else:
            self.entries = grub_entries.parse_grub_cfg(text, source=source)
        self._load_default_grub_settings()
        self._render()
        self._status(f"Entradas cargadas: {len(self.entries)} ({source})")

    def _load_default_grub_settings(self) -> None:
        path = Path("/etc/default/grub")
        vals = {}
        content = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        g = lambda key: grub_config.get_value(content, key) or ""
        self.default_entry.set_text(g("GRUB_DEFAULT"))
        self.timeout_entry.set_text(g("GRUB_TIMEOUT"))
        self.distributor_entry.set_text(g("GRUB_DISTRIBUTOR"))
        self.submenu_check.set_active(g("GRUB_DISABLE_SUBMENU").lower() in ("true", "yes", "1"))

    def _default_grub_overrides(self) -> dict[str, str]:
        out: dict[str, str] = {}
        if self.default_entry.get_text().strip():
            out["GRUB_DEFAULT"] = self.default_entry.get_text().strip()
        if self.timeout_entry.get_text().strip():
            out["GRUB_TIMEOUT"] = self.timeout_entry.get_text().strip()
        if self.distributor_entry.get_text().strip():
            out["GRUB_DISTRIBUTOR"] = self.distributor_entry.get_text().strip()
        out["GRUB_DISABLE_SUBMENU"] = "true" if self.submenu_check.get_active() else "false"
        return out

    # ---------- Rendering ----------
    def _render(self) -> None:
        self.store.clear()
        for i, (e, depth) in enumerate(grub_entries.flatten_entries(self.entries)):
            prefix = "  " * depth + ("▸ " if e.type == "submenu" else "")
            self.store.append([i, prefix + e.title, e.primary_class, e.entry_id])
        self._notify_entries()
        if len(self.store) > 0:
            self.tree.get_selection().select_path(Gtk.TreePath.new_first())
        else:
            self._last_selected_idx = None
            self._body_buffer().set_text("")

    def _body_buffer(self):
        return self.body_view.get_buffer()

    def _flat_entries(self) -> list[tuple[grub_entries.GrubEntry, int]]:
        return grub_entries.flatten_entries(self.entries)

    def _selected_flat_index(self) -> int | None:
        model, it = self.tree.get_selection().get_selected()
        if not it:
            return None
        return int(model.get_value(it, 0))

    def _get_entry_at_flat(self, idx: int) -> grub_entries.GrubEntry | None:
        flat = self._flat_entries()
        return flat[idx][0] if 0 <= idx < len(flat) else None

    def _notify_entries(self) -> None:
        if self.on_entries_changed:
            self.on_entries_changed(self.entry_dicts())

    def entry_dicts(self) -> list[dict[str, str]]:
        return [
            {
                "title": e.title,
                "class": e.primary_class or (e.children[0].primary_class if e.children else ""),
                "id": e.entry_id,
                "type": e.type,
            }
            for e in self.entries
        ]

    def _on_selected(self, _sel) -> None:
        if self._last_selected_idx is not None and self._last_selected_idx != self._selected_flat_index():
            self._save_body()
        idx = self._selected_flat_index()
        self._last_selected_idx = idx
        entry = self._get_entry_at_flat(idx) if idx is not None else None
        self._body_buffer().set_text(entry.body if entry else "")

    def _save_body(self) -> None:
        idx = self._last_selected_idx if self._last_selected_idx is not None else self._selected_flat_index()
        entry = self._get_entry_at_flat(idx) if idx is not None else None
        if entry is None:
            return
        buf = self._body_buffer()
        start, end = buf.get_bounds()
        entry.body = buf.get_text(start, end, True)

    def _on_cell_edited(self, _rend, path, new_text, col: int) -> None:
        self._save_body()
        it = self.store.get_iter(path)
        idx = int(self.store.get_value(it, 0))
        entry = self._get_entry_at_flat(idx)
        if not entry:
            return
        if col == 1:
            prefix = "  " * self._flat_entries()[idx][1] + ("▸ " if entry.type == "submenu" else "")
            if new_text.startswith(prefix):
                new_text = new_text[len(prefix):]
            entry.title = new_text
        elif col == 2:
            entry.classes = ([new_text.strip()] if new_text.strip() else [])
        self._render()
        self._on_selected(None)

    # ---------- Actions ----------
    def _on_add(self):
        self._save_body()
        dlg = Gtk.Dialog(title="Agregar entrada personalizada", transient_for=self.get_toplevel(), flags=0)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OK, Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_spacing(6)
        box.set_border_width(10)
        box.add(Gtk.Label(label="Título:", xalign=0))
        title_e = Gtk.Entry()
        title_e.set_text("Mi sistema")
        box.add(title_e)
        box.add(Gtk.Label(label="Clase GRUB (determina el icono en icons/<clase>.png):", xalign=0))
        class_e = Gtk.Entry()
        class_e.set_text("custom")
        box.add(class_e)
        box.add(Gtk.Label(label="Comandos GRUB (cuerpo del menuentry):", xalign=0))
        body_v = Gtk.TextView()
        body_v.set_monospace(True)
        body_v.set_size_request(360, 100)
        body_v.get_buffer().set_text("    echo 'Arrancando…'\n    sleep 1\n    reboot")
        box.add(body_v)
        dlg.set_default_response(Gtk.ResponseType.OK)
        box.show_all()
        resp = dlg.run()
        title = title_e.get_text().strip()
        cls = class_e.get_text().strip()
        buf = body_v.get_buffer()
        s, e = buf.get_bounds()
        body = buf.get_text(s, e, True)
        dlg.destroy()
        if resp != Gtk.ResponseType.OK or not title:
            return
        self.entries.append(
            grub_entries.GrubEntry(
                title=title,
                type="menuentry",
                classes=[cls] if cls else [],
                entry_id=cls,
                body=body,
                source="40_custom",
            )
        )
        self._render()
        self.tree.get_selection().select_path(Gtk.TreePath.new_path([len(self.store) - 1]))

    def _on_delete(self):
        self._save_body()
        idx = self._selected_flat_index()
        if idx is None:
            return
        entry = self._get_entry_at_flat(idx)
        if not entry or not confirm(self.get_toplevel(), "Eliminar entrada", f"¿Eliminar '{entry.title}' de la lista?"):
            return
        self._remove_flat(idx)
        self._render()

    def _on_move(self, delta: int):
        self._save_body()
        idx = self._selected_flat_index()
        if idx is None:
            return
        entries = self._flat_entries()
        new_idx = idx + delta
        if not (0 <= new_idx < len(entries)):
            return
        e1, e2 = entries[idx][0], entries[new_idx][0]
        if e1.type != e2.type:
            return
        e1.title, e2.title = e2.title, e1.title
        e1.classes, e2.classes = e2.classes, e1.classes
        e1.entry_id, e2.entry_id = e2.entry_id, e1.entry_id
        e1.body, e2.body = e2.body, e1.body
        self._render()
        self.tree.get_selection().select_path(Gtk.TreePath.new_path([new_idx]))

    def _remove_flat(self, idx: int) -> None:
        flat = self._flat_entries()
        target = flat[idx][0]
        for parent in self.entries:
            if target in parent.children:
                parent.children.remove(target)
                return
        if target in self.entries:
            self.entries.remove(target)

    def _append_log(self, line: str) -> bool:
        buf = self.log_view.get_buffer()
        buf.insert(buf.get_end_iter(), line)
        return False

    def _on_apply(self):
        if not self.entries:
            show_error(self.get_toplevel(), "Sin entradas", "No hay entradas para aplicar.")
            return
        self._save_body()
        msg = (
            "Esto guardará la lista de sistemas editada y generará\n"
            "/etc/grub.d/45_grub_editor_gui. Para evitar entradas duplicadas,\n"
            "desactivará los generadores originales de entradas (con backups),\n"
            "pero conservará activos 00_header y 05_debian_theme para mantener\n"
            "la configuración gráfica y el tema de GRUB. Después ejecutará\n"
            "update-grub.\n\n"
            "Podrás volver atrás con «Restaurar generadores».\n\n¿Continuar?"
        )
        if not confirm(self.get_toplevel(), "Aplicar lista de sistemas", msg, ok_label="Aplicar"):
            return
        buf = self.log_view.get_buffer()
        buf.set_text("")
        self._status("Aplicando lista de sistemas vía pkexec…")

        def worker():
            res = installer_service.apply_grub_entries(
                grub_entries.state_from_entries(self.entries)["entries"],
                default_grub_overrides=self._default_grub_overrides(),
                on_line=lambda line: GLib.idle_add(self._append_log, line),
            )
            GLib.idle_add(self._apply_done, res)
        threading.Thread(target=worker, daemon=True).start()

    def _apply_done(self, res: installer_service.ApplyResult) -> None:
        if res.ok:
            self._status("Lista de sistemas aplicada y GRUB regenerado.")
            show_info(self.get_toplevel(), "Lista de sistemas actualizada", "Se aplicaron los cambios y se ejecutó update-grub.")
        else:
            self._status("Error al aplicar la lista de sistemas.")
            show_error(self.get_toplevel(), "No se pudo aplicar", res.error or "Error desconocido")

    def _on_restore(self):
        if not confirm(
            self.get_toplevel(),
            "Restaurar generadores del sistema",
            "Se reactivarán los generadores originales de /etc/grub.d, se eliminará "
            "el generador personalizado y se ejecutará update-grub.\n\n¿Continuar?",
            ok_label="Restaurar",
        ):
            return
        buf = self.log_view.get_buffer()
        buf.set_text("")
        self._status("Restaurando generadores del sistema…")

        def worker():
            res = installer_service.restore_grub_generators(
                on_line=lambda line: GLib.idle_add(self._append_log, line)
            )
            GLib.idle_add(self._restore_done, res)
        threading.Thread(target=worker, daemon=True).start()

    def _restore_done(self, res: installer_service.ApplyResult) -> None:
        if res.ok:
            show_info(self.get_toplevel(), "Generadores restaurados", "Se restauraron los generadores originales de GRUB.")
            self.reload_from_system()
        else:
            show_error(self.get_toplevel(), "No se pudo restaurar", res.error or "Error desconocido")
