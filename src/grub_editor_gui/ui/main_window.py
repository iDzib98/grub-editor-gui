from __future__ import annotations

import os
import shutil
import tempfile
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Gdk  # noqa: E402

from ..core import theme_model
from ..core import grub_config
from ..core import grub_entries
from ..core.preview_service import PreviewService
from ..core.installer_service import apply_theme, apply_plymouth_theme, stage_theme_source
from ..core.system import detect_system
from .theme_editor import ThemeEditor
from .preview_panel import PreviewPanel
from .icon_manager import IconManagerPanel
from .menu_entries_panel import MenuEntriesPanel
from .plymouth_panel import PlymouthPanel
from .dialogs import show_error, show_info, confirm


def _template_dir() -> Path:
    # Package data location (works in source and installed).
    return Path(__file__).resolve().parent.parent / "templates" / "default_theme"


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application):
        super().__init__(application=application, title="GRUB Theme Editor")
        self.set_default_size(1200, 800)
        self.set_position(Gtk.WindowPosition.CENTER)

        self.current_dir: Path | None = None
        self._saved_text: str = ""
        self._dirty: bool = False
        self.preview_service = PreviewService()

        self._build_ui()
        self.editor._preview_res_combo.connect("changed", self._on_approx_resolution_changed)
        self.preview_panel.res_combo.connect("changed", self._on_qemu_resolution_changed)
        self._sync_approx_resolution(self.preview_panel.res_combo.get_active_text())
        self._update_title()
        self._refresh_system_status()
        self.connect("delete-event", self._on_delete)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(outer)

        outer.pack_start(self._build_toolbar(), False, False, 0)

        # Main paned: left (files) / right (editor)
        hpaned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        hpaned.set_position(260)
        outer.pack_start(hpaned, True, True, 0)

        # Left: file list
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        left_box.set_border_width(6)
        hpaned.pack1(left_box, resize=False, shrink=False)

        left_box.pack_start(Gtk.Label(label="Archivos del tema", xalign=0), False, False, 0)
        self.file_store = Gtk.ListStore(str, str)  # name, fullpath
        self.file_tree = Gtk.TreeView(model=self.file_store)
        renderer = Gtk.CellRendererText()
        col = Gtk.TreeViewColumn("Archivo", renderer, text=0)
        self.file_tree.append_column(col)
        self.file_tree.connect("row-activated", self._on_file_activated)
        file_scroll = Gtk.ScrolledWindow()
        file_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        file_scroll.add(self.file_tree)
        left_box.pack_start(file_scroll, True, True, 0)

        self.path_label = Gtk.Label(label="Sin tema cargado")
        self.path_label.set_xalign(0)
        self.path_label.set_line_wrap(True)
        self.path_label.set_selectable(True)
        left_box.pack_start(self.path_label, False, False, 4)

        # Right: editor + preview
        vpaned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        vpaned.set_position(480)
        hpaned.pack2(vpaned, resize=True, shrink=False)

        self.editor = ThemeEditor(on_changed=self._on_editor_changed)
        visual_page, text_page = self.editor.take_editor_pages()
        self.icon_panel = IconManagerPanel(on_changed=self._on_assets_changed)
        self.entries_panel = MenuEntriesPanel(
            on_entries_changed=self._on_entries_changed,
            on_status=self._set_status,
        )
        self.plymouth_panel = PlymouthPanel(on_apply=self._on_apply_plymouth)

        self.main_notebook = Gtk.Notebook()
        self.main_notebook.append_page(visual_page, Gtk.Label(label="Visual"))
        self.main_notebook.append_page(text_page, Gtk.Label(label="Texto (theme.txt)"))
        self.main_notebook.append_page(self.icon_panel, Gtk.Label(label="Iconos"))
        self.main_notebook.append_page(self.entries_panel, Gtk.Label(label="Entradas GRUB"))
        self.main_notebook.append_page(self.plymouth_panel, Gtk.Label(label="Plymouth"))
        self.main_notebook.connect("switch-page", self._on_main_tab_switched)
        vpaned.pack1(self.main_notebook, resize=True, shrink=False)

        self.preview_panel = PreviewPanel(
            on_preview=self._on_preview,
            on_stop=self._on_stop_preview,
            on_apply=self._on_apply,
        )
        vpaned.pack2(self.preview_panel, resize=False, shrink=False)

        # Status bar
        self.statusbar = Gtk.Statusbar()
        self._status_ctx = self.statusbar.get_context_id("main")
        outer.pack_start(self.statusbar, False, False, 0)

        self.show_all()

    def _build_toolbar(self) -> Gtk.Widget:
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        toolbar.set_border_width(6)

        btn_open = Gtk.Button(label="Abrir tema…")
        btn_open.connect("clicked", lambda *_: self.action_open())
        toolbar.pack_start(btn_open, False, False, 0)

        btn_system = Gtk.Button(label="Tema del sistema")
        btn_system.set_tooltip_text("Abre el tema configurado actualmente en /etc/default/grub (GRUB_THEME)")
        btn_system.connect("clicked", lambda *_: self.action_open_system_theme())
        toolbar.pack_start(btn_system, False, False, 0)

        btn_new = Gtk.Button(label="Nuevo desde plantilla…")
        btn_new.connect("clicked", lambda *_: self.action_new_from_template())
        toolbar.pack_start(btn_new, False, False, 0)

        btn_save = Gtk.Button(label="Guardar")
        btn_save.connect("clicked", lambda *_: self.action_save())
        toolbar.pack_start(btn_save, False, False, 0)

        btn_save_as = Gtk.Button(label="Guardar como…")
        btn_save_as.connect("clicked", lambda *_: self.action_save_as())
        toolbar.pack_start(btn_save_as, False, False, 0)

        btn_reload = Gtk.Button(label="Recargar")
        btn_reload.connect("clicked", lambda *_: self.action_reload())
        toolbar.pack_start(btn_reload, False, False, 0)

        toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 6)

        btn_validate = Gtk.Button(label="Validar")
        btn_validate.connect("clicked", lambda *_: self.action_validate())
        toolbar.pack_start(btn_validate, False, False, 0)

        # Spacer
        spacer = Gtk.Label()
        spacer.set_hexpand(True)
        toolbar.pack_start(spacer, True, True, 0)

        self.dirty_label = Gtk.Label(label="")
        toolbar.pack_start(self.dirty_label, False, False, 6)

        return toolbar

    # ---------- Status / title ----------
    def _set_status(self, msg: str) -> None:
        if not hasattr(self, "statusbar"):
            return
        self.statusbar.pop(self._status_ctx)
        self.statusbar.push(self._status_ctx, msg)
        if hasattr(self, "preview_panel"):
            self.preview_panel.set_status(msg)

    def _update_title(self) -> None:
        name = self.current_dir.name if self.current_dir else "(sin tema)"
        dirty = " • modificado" if self._dirty else ""
        self.set_title(f"GRUB Theme Editor — {name}{dirty}")
        self.dirty_label.set_markup("<span foreground='#c0392b'><b>Modificado</b></span>" if self._dirty else "<span foreground='#27ae60'>Sin cambios</span>")
        self.path_label.set_text(str(self.current_dir) if self.current_dir else "Sin tema cargado")

    def _refresh_system_status(self) -> None:
        info = detect_system()
        parts = []
        parts.append("qemu: sí" if info.has_qemu else "qemu: NO")
        parts.append("kvm: sí" if info.has_kvm else "kvm: no")
        parts.append("preview: sí" if info.has_grub2_theme_preview else "preview: NO (grub2-theme-preview)")
        parts.append("mtools: sí" if info.has_mtools else "mtools: NO")
        parts.append("xorriso: sí" if info.has_xorriso else "xorriso: NO")
        parts.append("update-grub: sí" if info.update_grub_cmd else "update-grub: NO")
        parts.append("pkexec: sí" if info.has_pkexec else "pkexec: NO")
        msg = "Sistema: " + " | ".join(parts)
        theme_dir = grub_config.get_system_theme_dir()
        if theme_dir:
            msg += f"  ||  Tema del sistema: {theme_dir.name} ({theme_dir})"
        self._set_status(msg)

    # ---------- File list ----------
    def _refresh_file_list(self) -> None:
        self.file_store.clear()
        if not self.current_dir:
            return
        files = theme_model.list_theme_files(self.current_dir)
        for p in files:
            try:
                rel = str(p.relative_to(self.current_dir))
            except Exception:
                rel = p.name
            self.file_store.append([rel, str(p)])

    def _on_file_activated(self, _tree, path, _col) -> None:
        model = self.file_tree.get_model()
        itr = model.get_iter(path)
        full = model.get_value(itr, 1)
        if not full:
            return
        p = Path(full)
        # Open text-like files in editor? For now just open with xdg-open.
        if p.suffix.lower() in {".txt", ".pf2", ".png", ".jpg", ".jpeg", ".svg"} or p.name == "theme.txt":
            # theme.txt is already in editor; for others open externally
            if p.name == "theme.txt":
                self._set_status(f"Editando: {p}")
                return
        try:
            import subprocess
            subprocess.Popen(["xdg-open", str(p)])
        except Exception as e:
            show_error(self, "No se pudo abrir el archivo", str(e))

    # ---------- Editor state ----------
    def _on_editor_changed(self) -> None:
        current = self.editor.get_text()
        self._dirty = (current != self._saved_text)
        self._update_title()

    def _on_assets_changed(self) -> None:
        self._refresh_file_list()

    def _on_entries_changed(self, entries: list[dict[str, str]]) -> None:
        self.editor.preview_canvas.set_entries(entries)
        self.icon_panel.set_entries(entries)

    def _set_combo_text(self, combo: Gtk.ComboBoxText, value: str) -> bool:
        model = combo.get_model()
        if model is None:
            return False
        for index in range(model.iter_n_children(None)):
            if combo.get_active_text() == value:
                return True
            path = Gtk.TreePath.new_from_indices([index])
            itr = model.get_iter(path)
            if model.get_value(itr, 0) == value:
                combo.set_active(index)
                return True
        return False

    def _sync_approx_resolution(self, value: str | None) -> None:
        # QEMU's "auto" mode is approximated at the panel's default mode.
        target = value if value and value != "auto" else "1024x768"
        self._set_combo_text(self.editor._preview_res_combo, target)

    def _on_qemu_resolution_changed(self, combo) -> None:
        self._sync_approx_resolution(combo.get_active_text())

    def _on_approx_resolution_changed(self, combo) -> None:
        target = combo.get_active_text()
        if not target:
            return
        qemu_combo = self.preview_panel.res_combo
        if qemu_combo.get_active_text() != target:
            self._set_combo_text(qemu_combo, target)

    def _sync_visual_if_needed(self) -> None:
        # If the visual tab is active, apply visual form to text before save/preview.
        if self.main_notebook.get_current_page() == 0:
            self.editor.apply_visual_to_text()

    def _on_main_tab_switched(self, notebook, page, page_num) -> None:
        self.editor._on_tab_switched(notebook, page, page_num)
        if page_num == 4:
            self.preview_panel.hide()
        else:
            self.preview_panel.show()

    def _confirm_discard_if_dirty(self) -> bool:
        if not self._dirty:
            return True
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Hay cambios sin guardar",
        )
        dlg.format_secondary_text("¿Quieres descartar los cambios?")
        dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dlg.add_button("Descartar", Gtk.ResponseType.OK)
        resp = dlg.run()
        dlg.destroy()
        return resp == Gtk.ResponseType.OK

    # ---------- Actions ----------
    def action_open(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        chooser = Gtk.FileChooserDialog(
            title="Abrir carpeta de tema GRUB",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        # Default to /boot/grub/themes if exists
        themes_dir = Path("/boot/grub/themes")
        if themes_dir.is_dir():
            chooser.set_current_folder(str(themes_dir))
        resp = chooser.run()
        folder = chooser.get_filename()
        chooser.destroy()
        if resp != Gtk.ResponseType.OK or not folder:
            return
        self.load_theme_dir(Path(folder))

    def action_open_system_theme(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        theme_dir = grub_config.get_system_theme_dir()
        if not theme_dir:
            show_error(
                self,
                "No se encontró tema del sistema",
                "No se encontró GRUB_THEME configurado en /etc/default/grub, o la ruta no es válida.",
            )
            return
        if not theme_dir.exists():
            show_error(self, "Tema no encontrado", f"La ruta configurada no existe:\n{theme_dir}")
            return

        # If not writable, offer to create a working copy.
        can_write = os.access(theme_dir, os.W_OK) and os.access(theme_dir / "theme.txt", os.W_OK | os.F_OK) if (theme_dir / "theme.txt").exists() else os.access(theme_dir, os.W_OK)
        if not can_write:
            dlg = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text="El tema del sistema está en una ubicación protegida",
            )
            dlg.format_secondary_text(
                f"Tema detectado:\n{theme_dir}\n\n"
                "No tienes permisos de escritura en /boot. Puedes crear una copia de trabajo "
                "en tu carpeta personal para editarla y luego aplicarla al sistema."
            )
            dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
            dlg.add_button("Abrir solo lectura", Gtk.ResponseType.NO)
            dlg.add_button("Crear copia de trabajo", Gtk.ResponseType.YES)
            dlg.set_default_response(Gtk.ResponseType.YES)
            resp = dlg.run()
            dlg.destroy()
            if resp == Gtk.ResponseType.CANCEL or resp == Gtk.ResponseType.DELETE_EVENT:
                return
            if resp == Gtk.ResponseType.YES:
                self._copy_system_theme_to_workspace(theme_dir)
                return
            # NO = open read-only

        self.load_theme_dir(theme_dir)
        if not os.access(theme_dir, os.W_OK):
            self._set_status(f"Tema del sistema cargado (solo lectura): {theme_dir}")

    def _copy_system_theme_to_workspace(self, source_dir: Path) -> None:
        base = Path.home() / "grub-themes"
        suggested = base / source_dir.name
        name = self._prompt_text(
            "Copia de trabajo",
            f"Se copiará el tema a una carpeta editable.\nCarpeta destino (se creará):",
            str(suggested),
        )
        if not name:
            return
        dest = Path(name).expanduser()
        if dest.exists():
            show_error(self, "Ya existe", f"La carpeta ya existe:\n{dest}")
            return
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source_dir, dest)
        except Exception as e:
            show_error(self, "No se pudo copiar el tema", str(e))
            return
        self.load_theme_dir(dest)
        self._set_status(f"Copia de trabajo creada: {dest}")

    def action_save_as(self) -> None:
        if not self.current_dir and not self.editor.get_text().strip():
            show_error(self, "Sin tema", "No hay nada que guardar.")
            return
        self._sync_visual_if_needed()
        chooser = Gtk.FileChooserDialog(
            title="Guardar tema como (carpeta destino)",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        chooser.set_current_folder(str(Path.home()))
        resp = chooser.run()
        folder = chooser.get_filename()
        chooser.destroy()
        if resp != Gtk.ResponseType.OK or not folder:
            return
        name = self._prompt_text("Nombre de la carpeta del tema", "Nombre:", (self.current_dir.name if self.current_dir else "mi-tema-grub"))
        if not name:
            return
        name = name.strip()
        if "/" in name or name in {".", ".."}:
            show_error(self, "Nombre inválido", "El nombre no puede contener '/'.")
            return
        dest = Path(folder) / name
        if dest.exists():
            show_error(self, "Ya existe", f"La carpeta ya existe:\n{dest}")
            return
        try:
            # If we have a current dir, copy it entirely (to keep assets), then overwrite theme.txt.
            if self.current_dir and self.current_dir.exists():
                shutil.copytree(self.current_dir, dest)
            else:
                dest.mkdir(parents=True, exist_ok=True)
            text = self.editor.get_text()
            theme_model.save_theme_text(dest, text)
        except Exception as e:
            show_error(self, "No se pudo guardar", str(e))
            return
        self.load_theme_dir(dest)
        self._set_status(f"Tema guardado como: {dest}")

    def action_new_from_template(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        chooser = Gtk.FileChooserDialog(
            title="Crear nuevo tema (elige carpeta destino)",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Crear aquí", Gtk.ResponseType.OK)
        chooser.set_current_folder(str(Path.home()))
        resp = chooser.run()
        folder = chooser.get_filename()
        chooser.destroy()
        if resp != Gtk.ResponseType.OK or not folder:
            return

        # Ask for name
        name = self._prompt_text("Nombre del tema", "Nombre de la carpeta del nuevo tema:", "mi-tema-grub")
        if not name:
            return
        name = name.strip()
        if "/" in name or name in {".", ".."}:
            show_error(self, "Nombre inválido", "El nombre no puede contener '/'.")
            return
        dest = Path(folder) / name
        if dest.exists():
            show_error(self, "Ya existe", f"La carpeta ya existe:\n{dest}")
            return
        tpl = _template_dir()
        if not tpl.is_dir():
            show_error(self, "Plantilla no encontrada", f"No se encontró la plantilla en:\n{tpl}")
            return
        try:
            shutil.copytree(tpl, dest)
        except Exception as e:
            show_error(self, "No se pudo crear el tema", str(e))
            return
        self.load_theme_dir(dest)
        self._set_status(f"Tema creado desde plantilla: {dest}")

    def _prompt_text(self, title: str, label: str, default: str = "") -> str | None:
        dlg = Gtk.Dialog(title=title, transient_for=self, flags=0)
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
        if resp != Gtk.ResponseType.OK:
            return None
        return value

    def load_theme_dir(self, directory: Path) -> None:
        directory = directory.resolve()
        model = theme_model.load_theme(directory)
        self.current_dir = directory
        text = model.text
        if not model.theme_txt_path.exists():
            # Offer to create an empty theme.txt
            text = "# theme.txt\n"
            self._set_status(f"Aviso: no existía theme.txt en {directory}. Se creará al guardar.")
        self.editor.set_theme_dir(directory)
        self.icon_panel.set_theme_dir(directory)
        self.editor.set_text(text)
        self._saved_text = self.editor.get_text()
        self._dirty = False
        self.preview_panel.set_theme_name(directory.name)
        self._refresh_file_list()
        self._update_title()
        if model.parse_errors:
            self.preview_panel.append_log("[Carga] Avisos:\n" + "\n".join(f"- {e}" for e in model.parse_errors) + "\n")
        writable = self._can_write_current_theme()
        suffix = "" if writable else " (solo lectura: usa 'Guardar como…')"
        self._set_status(f"Tema cargado: {directory}{suffix}")

    def _can_write_current_theme(self) -> bool:
        if not self.current_dir or not os.access(self.current_dir, os.W_OK | os.X_OK):
            return False
        theme_txt = self.current_dir / theme_model.THEME_TXT
        return not theme_txt.exists() or os.access(theme_txt, os.W_OK)

    def action_save(self) -> bool:
        if not self.current_dir:
            show_error(self, "Sin tema", "Abre o crea un tema primero.")
            return False
        if not self._can_write_current_theme():
            show_error(
                self,
                "Sin permisos de escritura",
                f"No se puede guardar en:\n{self.current_dir}\n\n"
                "Usa \"Guardar como…\" para crear una copia de trabajo en tu carpeta personal.",
            )
            return False
        self._sync_visual_if_needed()
        text = self.editor.get_text()
        # Normalize trailing newline like save_theme_text does.
        normalized = text if text.endswith("\n") else text + "\n"
        try:
            theme_model.save_theme_text(self.current_dir, normalized)
        except Exception as e:
            show_error(self, "No se pudo guardar", str(e))
            return False
        # Keep buffer in sync with saved form.
        if self.editor.get_text() != normalized:
            self.editor.set_text(normalized)
        self._saved_text = self.editor.get_text()
        self._dirty = False
        self._refresh_file_list()
        self._update_title()
        self._set_status(f"Guardado: {self.current_dir / theme_model.THEME_TXT}")
        return True

    def action_reload(self) -> None:
        if not self.current_dir:
            return
        if not self._confirm_discard_if_dirty():
            return
        self.load_theme_dir(self.current_dir)

    def action_validate(self) -> None:
        if not self.current_dir:
            show_error(self, "Sin tema", "Abre o crea un tema primero.")
            return
        self._sync_visual_if_needed()
        text = self.editor.get_text()
        issues = theme_model.basic_validate(text)
        # Check referenced assets
        for key in ("desktop-image",):
            val = theme_model.get_global(text, key)
            if val:
                p = theme_model.resolve_theme_asset(self.current_dir, val)
                if p and not p.exists():
                    issues.append(f"Recurso no encontrado: {key} -> {val} ({p})")
        if not issues:
            show_info(self, "Validación", "No se encontraron problemas básicos.")
            self._set_status("Validación: OK")
        else:
            msg = "\n".join(f"- {i}" for i in issues)
            show_info(self, "Validación (avisos)", msg)
            self._set_status(f"Validación: {len(issues)} aviso(s)")

    # ---------- Preview ----------
    def _on_preview(self) -> None:
        if not self.current_dir:
            show_error(self, "Sin tema", "Abre o crea un tema primero.")
            return
        # Save before preview to render the actual files.
        if not self.action_save():
            return

        ok, msg = self.preview_service.backend_status()
        self.preview_panel.append_log(f"\n[Preview] {msg}\n")
        if not ok:
            show_error(self, "Preview no disponible", msg)
            self._set_status("Preview no disponible.")
            return

        resolution = self.preview_panel.get_resolution()
        extra_args: list[str] = []
        preview_cfg_path: str | None = None
        if self.entries_panel.entries:
            fd, preview_cfg_path = tempfile.mkstemp(prefix="grub-preview-", suffix=".cfg")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(grub_entries.build_preview_cfg(self.entries_panel.entries))
                os.chmod(preview_cfg_path, 0o644)
                extra_args = ["--grub-cfg", preview_cfg_path]
            except Exception as e:
                self.preview_panel.append_log(f"[Preview] No se pudo generar grub.cfg de preview: {e}\n")
                try:
                    os.unlink(preview_cfg_path)
                except Exception:
                    pass
                preview_cfg_path = None

        self.preview_panel.clear_log()
        cmd_desc = f"$ grub2-theme-preview {self.current_dir}" + (f" --resolution {resolution}" if resolution else "") + (" --grub-cfg <entradas editadas>" if extra_args else "") + "\n\n"
        self.preview_panel.append_log(cmd_desc)
        self.preview_panel.set_running(True)
        self._set_status("Ejecutando vista previa… (cierra la ventana de QEMU para terminar)")

        def worker():
            result = self.preview_service.run_preview(
                self.current_dir,
                resolution=resolution,
                extra_args=extra_args,
                on_line=lambda line: GLib.idle_add(self.preview_panel.append_log, line),
            )
            def done():
                self.preview_panel.set_running(False)
                if preview_cfg_path:
                    try:
                        os.unlink(preview_cfg_path)
                    except Exception:
                        pass
                if result.ok:
                    self._set_status("Vista previa finalizada.")
                else:
                    err = result.error or "Error desconocido"
                    self._set_status(f"Vista previa terminó con error: {err}")
                    self.preview_panel.append_log(f"\n[Error] {err}\n")
            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_stop_preview(self) -> None:
        self.preview_service.stop()
        self.preview_panel.append_log("\n[Preview] Señal de detención enviada.\n")

    # ---------- Apply ----------
    def _on_apply(self) -> None:
        if not self.current_dir:
            show_error(self, "Sin tema", "Abre o crea un tema primero.")
            return
        self._sync_visual_if_needed()

        info = detect_system()
        if not info.has_pkexec:
            show_error(self, "Falta pkexec", "No se encontró 'pkexec'. Instala polkit para aplicar temas al sistema.")
            return
        if not info.update_grub_cmd:
            show_error(self, "Falta update-grub/grub-mkconfig", "No se encontró un comando para regenerar la configuración de GRUB.")
            return

        source_is_writable = self._can_write_current_theme()
        if source_is_writable and not self.action_save():
            return

        name = self.preview_panel.get_theme_name() or self.current_dir.name
        if not name or "/" in name or name in {".", ".."}:
            show_error(self, "Nombre inválido", "Indica un nombre de tema válido.")
            return

        issues = theme_model.basic_validate(self.editor.get_text())
        warn = ""
        if issues:
            warn = "\n\nAvisos de validación:\n" + "\n".join(f"- {i}" for i in issues[:8])

        readonly_note = ""
        if not source_is_writable:
            readonly_note = (
                "El tema original es de solo lectura. Se aplicará una copia temporal "
                "con los cambios actuales; el original no se modificará.\n\n"
            )
        msg = (
            f"Esto instalará el tema en:\n  /boot/grub/themes/{name}/\n\n"
            f"Y configurará GRUB_THEME en /etc/default/grub, luego ejecutará update-grub.\n\n"
            f"Se crearán backups automáticos en /var/backups/grub-editor-gui/.\n"
            "Si /etc/default/grub.d/cutefish-plymouth-theme.cfg fija el tema Cutefish, "
            "se respaldará y retirará; también dejarán de aplicarse los otros ajustes "
            "que contenga ese archivo.\n\n"
            f"{readonly_note}{warn}\n\n¿Continuar?"
        )
        if not confirm(self, "Aplicar tema al sistema", msg, ok_label="Aplicar tema"):
            return

        source_dir = self.current_dir
        staging = None
        if not source_is_writable:
            try:
                staging, source_dir = stage_theme_source(
                    self.current_dir, self.editor.get_text()
                )
            except Exception as e:
                show_error(
                    self,
                    "No se pudo preparar el tema",
                    f"No se pudo crear una copia temporal de:\n{self.current_dir}\n\n{e}",
                )
                return

        self.preview_panel.clear_log()
        self.preview_panel.append_log(f"[Aplicar] Instalando tema '{name}'...\n")
        self.preview_panel.set_running(True)
        self._set_status("Aplicando tema (se pedirá autorización)…")

        def worker():
            result = None
            apply_error = None
            try:
                result = apply_theme(
                    source_dir,
                    name,
                    run_update_grub=True,
                    on_line=lambda line: GLib.idle_add(self.preview_panel.append_log, line),
                )
            except Exception as e:
                apply_error = str(e)
            finally:
                if staging is not None:
                    staging.cleanup()

            def done():
                self.preview_panel.set_running(False)
                if result is not None and result.ok:
                    if source_is_writable:
                        self._set_status("Tema aplicado correctamente.")
                        suffix = ""
                    else:
                        self._set_status("Tema aplicado desde una copia temporal.")
                        suffix = (
                            "\n\nEl tema original se dejó intacto. Usa «Guardar como…» "
                            "si quieres conservar estos cambios como una copia editable."
                        )
                    show_info(
                        self,
                        "Tema aplicado",
                        f"El tema '{name}' se instaló y GRUB se actualizó.\n\n"
                        f"Reinicia para verlo en el menú de GRUB.{suffix}",
                    )
                else:
                    err = (
                        result.error if result is not None else apply_error
                    ) or "Error desconocido"
                    self._set_status(f"Error al aplicar: {err}")
                    show_error(self, "No se pudo aplicar el tema", err + "\n\nRevisa el registro para más detalles.")
            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_apply_plymouth(
        self, theme_name: str, source_dir: Path | None, display_name: str
    ) -> None:
        info = detect_system()
        if not info.has_pkexec:
            show_error(self, "Falta pkexec", "Instala polkit/pkexec para cambiar Plymouth.")
            return
        custom_text = (
            f"\nSe instalará una copia del tema en /usr/share/plymouth/themes/{theme_name}/."
            if source_dir is not None
            else ""
        )
        msg = (
            f"Se seleccionará el tema Plymouth «{display_name}» ({theme_name})"
            f"{custom_text}\n\n"
            "Se respaldará /etc/plymouth/plymouthd.conf en "
            "/var/backups/grub-editor-gui/ y se regenerará el initramfs. "
            "Los cambios se verán en el siguiente arranque.\n\n¿Continuar?"
        )
        if not confirm(self, "Aplicar tema Plymouth", msg, ok_label="Aplicar y regenerar"):
            return

        self._set_status("Aplicando Plymouth y regenerando initramfs… (se pedirá autorización)")

        def worker():
            result = None
            error = None
            try:
                result = apply_plymouth_theme(
                    theme_name,
                    source_dir,
                )
            except Exception as exc:
                error = str(exc)

            def done():
                if result is not None and result.ok:
                    self.plymouth_panel.refresh(selected_name=theme_name)
                    self._set_status(f"Tema Plymouth aplicado: {theme_name}")
                    show_info(
                        self,
                        "Plymouth actualizado",
                        f"El tema «{display_name}» quedó seleccionado y se regeneró el initramfs.\n\n"
                        "Reinicia el equipo para comprobar el splash de arranque.",
                    )
                else:
                    detail = (result.error if result is not None else error) or "Error desconocido"
                    self._set_status(f"Error al aplicar Plymouth: {detail}")
                    show_error(self, "No se pudo aplicar Plymouth", detail)

            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    # ---------- Lifecycle ----------
    def _on_delete(self, *_args):
        if not self._confirm_discard_if_dirty():
            return True  # block close
        self.preview_service.stop()
        return False
