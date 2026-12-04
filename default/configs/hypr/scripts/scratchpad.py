#!/usr/bin/env python3
"""A quiet page for the Hyprland scratchpad. Notes are saved as you type."""

import os
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

SAVE_PATH = Path.home() / ".config" / "hyprcore" / "scratchpad.txt"

# Layout only. Colors come from the active GTK theme (hyprcore).
CSS = """
window.scratch {
  border: 1px solid @headerbar_border_color;
}
.pad-status {
  opacity: 0.65;
}
textview.scratch-text {
  background: transparent;
}
textview.scratch-text text {
  background: transparent;
}
"""


class ScratchPad(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.hyprcore.Scratch")
        self._save_id = 0
        self._status_id = 0

    def do_activate(self):
        if self.get_active_window() is not None:
            self.get_active_window().present()
            return

        win = Gtk.ApplicationWindow(application=self, title="Scratch")
        win.add_css_class("scratch")
        win.set_default_size(920, 640)

        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Scratch"))
        header.set_show_title_buttons(True)
        self.status = Gtk.Label(label="")
        self.status.add_css_class("pad-status")
        header.pack_end(self.status)
        win.set_titlebar(header)

        display = Gdk.Display.get_default()
        if display is not None:
            provider = Gtk.CssProvider()
            provider.load_from_string(CSS)
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(16)
        root.set_margin_end(16)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)

        self.view = Gtk.TextView()
        self.view.add_css_class("scratch-text")
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.view.set_left_margin(0)
        self.view.set_right_margin(0)
        self.view.set_top_margin(4)
        self.view.set_bottom_margin(12)
        self.view.set_pixels_above_lines(6)
        self.view.set_accepts_tab(True)
        scroll.set_child(self.view)

        buf = self.view.get_buffer()
        text = ""
        if SAVE_PATH.is_file():
            text = SAVE_PATH.read_text(encoding="utf-8")
        if text:
            buf.set_text(text)
        buf.connect("changed", self._queue_save)

        root.append(scroll)
        win.set_child(root)
        win.present()
        self.view.grab_focus()

    def _queue_save(self, _buf):
        if self._save_id:
            GLib.source_remove(self._save_id)
        self._save_id = GLib.timeout_add(350, self._save)
        self.status.set_label("")

    def _save(self):
        self._save_id = 0
        buf = self.view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        SAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SAVE_PATH.with_suffix(".txt.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, SAVE_PATH)
        self.status.set_label("Saved")
        if self._status_id:
            GLib.source_remove(self._status_id)
        self._status_id = GLib.timeout_add(1200, self._clear_status)
        return False

    def _clear_status(self):
        self._status_id = 0
        self.status.set_label("")
        return False


if __name__ == "__main__":
    raise SystemExit(ScratchPad().run(None))
