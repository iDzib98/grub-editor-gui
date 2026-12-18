from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402


RESOLUTIONS = [
    "auto",
    "640x480",
    "800x600",
    "1024x768",
    "1280x720",
    "1366x768",
    "1600x900",
    "1920x1080",
]


class PreviewPanel(Gtk.Box):
    def __init__(self, on_preview=None, on_stop=None, on_apply=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.set_border_width(6)
        self.on_preview = on_preview
        self.on_stop = on_stop
        self.on_apply = on_apply

        # Controls row
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.pack_start(controls, False, False, 0)

        controls.pack_start(Gtk.Label(label="Resolución:"), False, False, 0)
        self.res_combo = Gtk.ComboBoxText()
        for r in RESOLUTIONS:
            self.res_combo.append_text(r)
        self.res_combo.set_active(3)  # 1024x768
        controls.pack_start(self.res_combo, False, False, 0)

        self.preview_btn = Gtk.Button(label="Previsualizar (QEMU)")
        self.preview_btn.connect("clicked", lambda *_: self.on_preview and self.on_preview())
        controls.pack_start(self.preview_btn, False, False, 0)

        self.stop_btn = Gtk.Button(label="Detener")
        self.stop_btn.set_sensitive(False)
        self.stop_btn.connect("clicked", lambda *_: self.on_stop and self.on_stop())
        controls.pack_start(self.stop_btn, False, False, 0)

        controls.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 4)

        controls.pack_start(Gtk.Label(label="Nombre al instalar:"), False, False, 0)
        self.theme_name_entry = Gtk.Entry()
        self.theme_name_entry.set_placeholder_text("mi-tema")
        self.theme_name_entry.set_width_chars(16)
        controls.pack_start(self.theme_name_entry, False, False, 0)

        self.apply_btn = Gtk.Button(label="Aplicar al sistema…")
        self.apply_btn.get_style_context().add_class("destructive-action")
        self.apply_btn.connect("clicked", lambda *_: self.on_apply and self.on_apply())
        controls.pack_start(self.apply_btn, False, False, 0)

        # Status
        self.status_label = Gtk.Label(label="Listo.")
        self.status_label.set_xalign(0)
        self.status_label.set_line_wrap(True)
        self.pack_start(self.status_label, False, False, 0)

        # Log output
        frame = Gtk.Frame(label="Salida / registro")
        self.pack_start(frame, True, True, 0)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_min_content_height(160)
        frame.add(scrolled)

        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_monospace(True)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        font = Pango.FontDescription("Monospace 9")
        self.log_view.modify_font(font)
        self.log_buffer = self.log_view.get_buffer()
        scrolled.add(self.log_view)

        self.show_all()

    def get_resolution(self) -> str | None:
        r = self.res_combo.get_active_text()
        if not r or r == "auto":
            return None
        return r

    def get_theme_name(self) -> str:
        return self.theme_name_entry.get_text().strip()

    def set_theme_name(self, name: str) -> None:
        self.theme_name_entry.set_text(name)

    def set_status(self, text: str) -> None:
        self.status_label.set_text(text)

    def append_log(self, text: str) -> None:
        end = self.log_buffer.get_end_iter()
        self.log_buffer.insert(end, text)
        # Auto-scroll
        mark = self.log_buffer.create_mark(None, self.log_buffer.get_end_iter(), False)
        self.log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def clear_log(self) -> None:
        self.log_buffer.set_text("")

    def set_running(self, running: bool) -> None:
        self.preview_btn.set_sensitive(not running)
        self.stop_btn.set_sensitive(running)
        self.apply_btn.set_sensitive(not running)
