from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def show_error(parent: Gtk.Window | None, title: str, message: str) -> None:
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=0,
        message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.OK,
        text=title,
    )
    dlg.format_secondary_text(message)
    dlg.run()
    dlg.destroy()


def show_info(parent: Gtk.Window | None, title: str, message: str) -> None:
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=0,
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.OK,
        text=title,
    )
    dlg.format_secondary_text(message)
    dlg.run()
    dlg.destroy()


def confirm(parent: Gtk.Window | None, title: str, message: str, ok_label: str = "Continuar") -> bool:
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        flags=0,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.CANCEL,
        text=title,
    )
    dlg.format_secondary_text(message)
    ok_btn = dlg.add_button(ok_label, Gtk.ResponseType.OK)
    ok_btn.get_style_context().add_class("destructive-action")
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.OK
