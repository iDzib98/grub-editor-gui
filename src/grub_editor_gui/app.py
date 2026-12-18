from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gio  # noqa: E402

from .ui.main_window import MainWindow


class GrubEditorApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.grubeditor.gui", flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = MainWindow(application=self)
        win.present()


def main() -> int:
    app = GrubEditorApp()
    return app.run(None)
