#!/usr/bin/env python3
"""GTK pages for the Waybar settings window. Replaces the Qt hypr-settings tabs."""
from __future__ import annotations

import configparser
import json
import math
import os
import platform
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, GLib, Pango, PangoCairo  # noqa: E402

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (
    "/usr/share/hyprcore",
    _HERE,
    os.path.expanduser("~/.local/share/hyprcore"),
):
    if _p and _p not in sys.path:
        sys.path.insert(0, _p)

import hyprcore_quick_settings as quick  # noqa: E402

_SCREEN_DIR = Path.home() / ".config" / "hyprcore-screensaver"
_SCREEN_INI = _SCREEN_DIR / "config.ini"
_SCREEN_UNIT = "hyprcore-screensaver-idle.service"
_SCREEN_MODES = (
    ("clock", "Clock"),
    ("rotate", "Rotate"),
    ("stars", "Stars"),
    ("aurora", "Aurora"),
    ("matrix", "Matrix"),
)
_SCREEN_IDLE = (
    (60, "1 minute"),
    (120, "2 minutes"),
    (300, "5 minutes"),
    (600, "10 minutes"),
    (900, "15 minutes"),
    (1800, "30 minutes"),
    (3600, "1 hour"),
)

_APP_CATEGORIES = (
    ("Web Browser", "x-scheme-handler/http"),
    ("Email", "x-scheme-handler/mailto"),
    ("Files", "inode/directory"),
    ("Text Editor", "text/plain"),
    ("Images", "image/png"),
    ("Video", "video/mp4"),
    ("Music", "audio/mpeg"),
    ("PDF", "application/pdf"),
    ("Archives", "application/zip"),
)

_CHROME_PREFS = Path.home() / ".config" / "hypr" / "hyprcore-window-chrome.json"
_PLUGIN_SO_CANDIDATES: dict[str, tuple[Path, ...]] = {}


class _SettingsPage(Gtk.Box):
    """Vertical page whose sections land in GNOME-style cards."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_margin_top(6)
        self.set_margin_bottom(10)
        self.set_margin_start(4)
        self.set_margin_end(6)
        self._card: Gtk.Box | None = None

    def _open_card(self) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("hyprcore-card")
        try:
            import hyprcore_choice_dialog as choice

            choice.paint_settings_card(card)
        except Exception:
            pass
        Gtk.Box.pack_start(self, card, False, False, 0)
        self._card = card
        return card

    def pack_start(self, child, expand=True, fill=True, padding=0):
        try:
            heading = bool(child.get_style_context().has_class("hyprcore-heading"))
        except Exception:
            heading = False
        if heading:
            self._card = None
            return Gtk.Box.pack_start(self, child, False, False, 0)
        if self._card is None:
            self._open_card()
        if expand and self._card is not None:
            self._card.set_vexpand(True)
            self.set_child_packing(self._card, True, True, 0, Gtk.PackType.START)
        return Gtk.Box.pack_start(self._card, child, expand, fill, padding)

    def pack_end(self, child, expand=True, fill=True, padding=0):
        return Gtk.Box.pack_end(self, child, expand, fill, padding)


def _page() -> Gtk.Box:
    return _SettingsPage()



def _list_icon(name: str) -> Gtk.Image:
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.DND)
    image.set_pixel_size(22)
    image.set_valign(Gtk.Align.CENTER)
    image.get_style_context().add_class("hyprcore-row-icon")
    return image


def _note(text: str) -> Gtk.Label:
    lbl = Gtk.Label(label=text, xalign=0.0)
    lbl.set_line_wrap(True)
    lbl.set_max_width_chars(52)
    lbl.set_selectable(True)
    lbl.get_style_context().add_class("hyprcore-subtitle")
    return lbl


def _section(text: str) -> Gtk.Label:
    lbl = Gtk.Label(label=text, xalign=0.0)
    lbl.get_style_context().add_class("hyprcore-heading")
    return lbl


def _chrome_prefs() -> dict[str, bool]:
    return {}


def _save_chrome_prefs(prefs: dict[str, bool]) -> None:
    """Window-chrome plugin prefs removed with hyprtabs."""
    return



def _plugin_so(name: str) -> str:
    for path in _PLUGIN_SO_CANDIDATES.get(name, ()):
        if path.is_file():
            return str(path)
    return ""


def _plugin_loaded(name: str) -> bool:
    ok, out = _run(["hyprctl", "-j", "plugin", "list"], timeout=3)
    if not ok:
        ok, out = _run(["hyprctl", "plugin", "list"], timeout=3)
        return ok and name.lower() in out.lower()
    try:
        rows = json.loads(out or "[]")
    except Exception:
        return name.lower() in (out or "").lower()
    if not isinstance(rows, list):
        return False
    needle = name.lower()
    return any(str(row.get("name") or "").lower() == needle for row in rows if isinstance(row, dict))



def _window_manager_py() -> str:
    for path in (
        Path.home() / ".config" / "hypr" / "window-manager.py",
        Path("/usr/share/hyprcore/hypr/window-manager.py"),
        Path("/usr/local/share/hyprcore/hypr/window-manager.py"),
    ):
        if path.is_file():
            return str(path)
    return ""



_PLUGIN_DIRS = (
    Path.home() / ".local/lib/hyprland/plugins",
    Path("/usr/local/lib/hyprland/plugins"),
    Path("/usr/lib/x86_64-linux-gnu/hyprland/plugins"),
)
_PLUGIN_COPY: dict[str, tuple[str, str]] = {}


def _plugin_key(path: Path) -> str:
    stem = path.stem
    if stem.lower().startswith("lib"):
        stem = stem[3:]
    return stem.lower()


def _installed_plugins() -> list[dict[str, str]]:
    """Every plugin .so on disk, one row each. Empty when nothing is installed."""
    found: dict[str, dict[str, str]] = {}
    for directory in _PLUGIN_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.so")):
            key = _plugin_key(path)
            if not key or key in found or key in {"hyprbars", "hyprspace", "hyprtabs"}:
                continue
            title, desc = _PLUGIN_COPY.get(key, ("", ""))
            if not title:
                raw = path.stem[3:] if path.stem.lower().startswith("lib") else path.stem
                title = raw[:1].upper() + raw[1:]
                desc = path.name
            found[key] = {"id": key, "path": str(path), "title": title, "desc": desc}
    return [found[key] for key in sorted(found, key=lambda item: found[item]["title"].casefold())]


def _plugin_enabled(plugin_id: str) -> bool:
    return _plugin_loaded(plugin_id)


def _set_plugin(plugin_id: str, path: str, on: bool) -> str:
    if on:
        if _plugin_loaded(plugin_id):
            return ""
        if not path:
            return f"{plugin_id} plugin was not found"
        ok, out = _run(["hyprctl", "plugin", "load", path], timeout=8)
        if not ok and not _plugin_loaded(plugin_id):
            return out or f"Could not enable {plugin_id}"
        return ""
    if not _plugin_loaded(plugin_id):
        return ""
    if not path:
        return f"Could not disable {plugin_id}"
    ok, out = _run(["hyprctl", "plugin", "unload", path], timeout=6)
    if _plugin_loaded(plugin_id):
        return out or f"Could not disable {plugin_id}"
    return ""


def plugins_page() -> Gtk.Widget:
    """Installed Hyprland plugins, each with its own on/off switch."""
    box = _page()
    box.pack_start(_section("Installed"), False, False, 0)
    plugins = _installed_plugins()
    if not plugins:
        box.pack_start(_note("No plugins are installed."), False, False, 0)
        return box
    status = _note("")
    status.set_no_show_all(True)
    status.hide()

    def _msg(text: str) -> None:
        if text:
            status.set_text(text)
            status.show()
        else:
            status.hide()

    for plugin in plugins:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        title = Gtk.Label(label=plugin["title"], xalign=0.0)
        title.get_style_context().add_class("hyprcore-row-title")
        desc = Gtk.Label(label=plugin["desc"], xalign=0.0)
        desc.get_style_context().add_class("hyprcore-subtitle")
        text.pack_start(title, False, False, 0)
        text.pack_start(desc, False, False, 0)
        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.set_active(_plugin_enabled(plugin["id"]))
        armed = {"ok": False}

        def _notify(widget: Gtk.Switch, *_a, item=plugin, gate=armed) -> None:
            if not gate["ok"]:
                return
            err = _set_plugin(item["id"], item["path"], bool(widget.get_active()))
            if not err:
                _msg("")
                return
            _msg(err)
            gate["ok"] = False
            widget.set_active(not widget.get_active())
            gate["ok"] = True

        sw.connect("notify::active", _notify)

        def _arm(gate=armed) -> bool:
            gate["ok"] = True
            return False

        GLib.idle_add(_arm)
        row.pack_start(text, True, True, 0)
        row.pack_end(sw, False, False, 0)
        box.pack_start(row, False, False, 0)
    box.pack_start(status, False, False, 0)
    return box

def _switch_row(label: str, active: bool, on_change) -> Gtk.Box:
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    row.get_style_context().add_class("hyprcore-pref-row")
    cap = Gtk.Label(label=label, xalign=0.0)
    cap.set_hexpand(True)
    sw = Gtk.Switch()
    sw.set_valign(Gtk.Align.CENTER)
    sw.set_active(bool(active))
    armed = {"ok": False}

    def _notify(widget: Gtk.Switch, *_a) -> None:
        if not armed["ok"]:
            return
        on_change(bool(widget.get_active()))

    sw.connect("notify::active", _notify)
    row.pack_start(cap, True, True, 0)
    row.pack_end(sw, False, False, 0)

    def _arm() -> bool:
        armed["ok"] = True
        return False

    GLib.idle_add(_arm)
    row._hyprcore_switch = sw  # type: ignore[attr-defined]
    return row


def _run(argv: list[str], timeout: float = 8.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            argv,
            text=True,
            timeout=timeout,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        return proc.returncode == 0, (proc.stdout or "").strip()
    except Exception as exc:
        return False, str(exc)


def _clear_log(scroll: Gtk.ScrolledWindow, view: Gtk.TextView) -> None:
    """Log views use the page color. The theme's text background is darker."""
    try:
        import hyprcore_choice_dialog as choice

        choice._style_text_well(scroll, view)
    except Exception:
        pass


def _button(label: str) -> Gtk.Button:
    btn = Gtk.Button(label=label)
    btn.set_relief(Gtk.ReliefStyle.NONE)
    btn.get_style_context().add_class("hyprcore-secondary")
    try:
        import hyprcore_choice_dialog as choice

        choice.paint_settings_button(btn)
    except Exception:
        pass
    return btn


def wifi_page() -> Gtk.Widget:
    box = _page()
    quick.pack_network_controls(box, quit_on_advanced=False, compact=False)
    return box


def ethernet_page() -> Gtk.Widget:
    return quick._ethernet_page()


def bluetooth_page() -> Gtk.Widget:
    box = _page()
    status = _note("Reading Bluetooth…")
    box.pack_start(status, False, False, 0)
    power = _button("Bluetooth")
    box.pack_start(power, False, False, 0)
    scan = _button("Scan")
    box.pack_start(scan, False, False, 0)
    box.pack_start(_section("Available devices"), False, False, 0)
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.SINGLE)
    lst.get_style_context().add_class("hyprcore-list")
    frame = Gtk.ScrolledWindow()
    frame.get_style_context().add_class("hyprcore-list-frame")
    frame.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    frame.set_size_request(-1, 220)
    frame.set_vexpand(True)
    frame.add(lst)
    box.pack_start(frame, True, True, 0)

    def _powered() -> bool:
        ok, out = _run(["bluetoothctl", "show"], timeout=4)
        return ok and "Powered: yes" in out

    def _fill(*_a) -> None:
        for child in list(lst.get_children()):
            lst.remove(child)
        on = _powered()
        power.set_label("Bluetooth On" if on else "Bluetooth Off")
        status.set_text("On" if on else "Off")
        ok, out = _run(["bluetoothctl", "devices"], timeout=4)
        if not ok:
            status.set_text(out or "bluetoothctl is not available")
            return
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) < 3 or parts[0] != "Device":
                continue
            mac, name = parts[1], parts[2]
            row = Gtk.ListBoxRow()
            row.get_style_context().add_class("hyprcore-list-row")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            lab = Gtk.Label(label=name, xalign=0.0)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            lab.get_style_context().add_class("hyprcore-row-title")
            detail = Gtk.Label(label=mac, xalign=0.0)
            detail.get_style_context().add_class("hyprcore-row-desc")
            inner.pack_start(lab, False, False, 0)
            inner.pack_start(detail, False, False, 0)
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            line.pack_start(_list_icon("bluetooth-active-symbolic"), False, False, 0)
            line.pack_start(inner, True, True, 0)
            row.add(line)
            row._mac = mac  # type: ignore[attr-defined]
            lst.add(row)
        lst.show_all()

    def _toggle(*_a) -> None:
        _run(["bluetoothctl", "power", "off" if _powered() else "on"], timeout=6)
        GLib.idle_add(_fill)

    def _connect(_lb, row) -> None:
        mac = getattr(row, "_mac", "")
        if not mac:
            return
        status.set_text(f"Connecting {mac}…")

        def work() -> None:
            ok, out = _run(["bluetoothctl", "connect", mac], timeout=20)
            GLib.idle_add(status.set_text, "Connected" if ok else (out or "Connect failed"))

        import threading

        threading.Thread(target=work, daemon=True).start()

    def _scan(*_a) -> None:
        status.set_text("Scanning…")

        def work() -> None:
            _run(["bluetoothctl", "--timeout", "6", "scan", "on"], timeout=10)
            GLib.idle_add(_fill)

        import threading

        threading.Thread(target=work, daemon=True).start()

    power.connect("clicked", _toggle)
    scan.connect("clicked", _scan)
    lst.connect("row-activated", _connect)
    _fill()
    return box


def _fmt_bytes(n: int) -> str:
    n = max(0, int(n or 0))
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{n / 1024:.1f} KB"
    if n < 1024**3:
        return f"{n / (1024 ** 2):.1f} MB"
    return f"{n / (1024 ** 3):.1f} GB"


def _nettop_script() -> str:
    for path in (
        os.path.join(_HERE, "hyprcore_nettop.py"),
        "/usr/share/hyprcore/hyprcore_nettop.py",
        os.path.expanduser("~/.local/share/hyprcore/hyprcore_nettop.py"),
    ):
        if os.path.isfile(path):
            return path
    return os.path.join(_HERE, "hyprcore_nettop.py")


def network_activity_page() -> Gtk.Widget:
    """Live per-process / per-host traffic (nettop-style) via privileged probe."""
    box = _page()
    box.pack_start(
        _note(
            "Shows TCP/UDP traffic by process and remote host. "
            "Start asks for your password so packet capture can run."
        ),
        False,
        False,
        0,
    )

    controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    start_btn = _button("Start")
    stop_btn = _button("Stop")
    stop_btn.set_sensitive(False)
    pause_btn = Gtk.ToggleButton(label="Pause")
    pause_btn.set_relief(Gtk.ReliefStyle.NONE)
    pause_btn.get_style_context().add_class("hyprcore-secondary")
    pause_btn.set_sensitive(False)
    zero_btn = Gtk.CheckButton(label="Hide idle")
    zero_btn.set_active(True)
    resolve_btn = Gtk.CheckButton(label="Resolve hosts")
    resolve_btn.set_active(True)
    controls.pack_start(start_btn, False, False, 0)
    controls.pack_start(stop_btn, False, False, 0)
    controls.pack_start(pause_btn, False, False, 0)
    controls.pack_start(zero_btn, False, False, 0)
    controls.pack_start(resolve_btn, False, False, 0)
    box.pack_start(controls, False, False, 0)

    status = _note("Idle — press Start to capture.")
    box.pack_start(status, False, False, 0)

    # columns: name, pid, recv, sent, total, sort_key
    store = Gtk.TreeStore(str, str, str, str, str, int)
    view = Gtk.TreeView(model=store)
    view.set_headers_visible(True)
    view.set_enable_tree_lines(True)
    # Always show hosts under each process — no collapse/expand toggles.
    view.set_show_expanders(False)
    view.get_style_context().add_class("hyprcore-list")
    view.connect("test-collapse-row", lambda *_a: True)
    for i, title, xalign in (
        (0, "Process / Host", 0.0),
        (1, "PID", 1.0),
        (2, "Recv", 1.0),
        (3, "Sent", 1.0),
        (4, "Total", 1.0),
    ):
        col = Gtk.TreeViewColumn(title)
        cell = Gtk.CellRendererText()
        cell.set_property("xalign", xalign)
        if i == 0:
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        col.pack_start(cell, True)
        col.add_attribute(cell, "text", i)
        col.set_expand(i == 0)
        col.set_min_width(72 if i else 160)
        view.append_column(col)

    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-list-frame")
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    scroll.set_size_request(-1, 320)
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)

    state: dict = {
        "proc": None,
        "thread": None,
        "running": False,
        "paused": False,
        "gen": 0,
    }

    def _apply_snapshot(gen: int, snap: dict) -> bool:
        if gen != state["gen"] or state["paused"]:
            return False
        store.clear()
        procs = snap.get("procs") or []
        for proc in procs:
            total = int(proc.get("recv") or 0) + int(proc.get("sent") or 0)
            parent = store.append(
                None,
                (
                    str(proc.get("cmd") or "—"),
                    str(proc.get("pid") if proc.get("pid") is not None else ""),
                    _fmt_bytes(int(proc.get("recv") or 0)),
                    _fmt_bytes(int(proc.get("sent") or 0)),
                    _fmt_bytes(total),
                    total,
                ),
            )
            for host in proc.get("hosts") or []:
                htotal = int(host.get("recv") or 0) + int(host.get("sent") or 0)
                label = host.get("name") or host.get("host") or "—"
                hip = host.get("host") or ""
                if label != hip and hip:
                    label = f"{label} ({hip})"
                store.append(
                    parent,
                    (
                        f"  {label}",
                        "",
                        _fmt_bytes(int(host.get("recv") or 0)),
                        _fmt_bytes(int(host.get("sent") or 0)),
                        _fmt_bytes(htotal),
                        htotal,
                    ),
                )
        view.expand_all()
        stats = snap.get("stats") or {}
        status.set_text(
            f"Live · packets {stats.get('packets', 0)} · "
            f"unmapped {_fmt_bytes(int(stats.get('unmapped_recv') or 0))}↓ "
            f"{_fmt_bytes(int(stats.get('unmapped_sent') or 0))}↑"
        )
        return False

    def _reader(gen: int, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            if gen != state["gen"]:
                break
            text = (line or "").strip()
            if not text:
                continue
            try:
                snap = json.loads(text)
            except json.JSONDecodeError:
                continue
            if "error" in snap:
                GLib.idle_add(status.set_text, f"Error: {snap['error']}")
                break
            GLib.idle_add(_apply_snapshot, gen, snap)
        code = proc.poll()
        def _done() -> bool:
            if gen != state["gen"]:
                return False
            state["running"] = False
            state["proc"] = None
            start_btn.set_sensitive(True)
            stop_btn.set_sensitive(False)
            pause_btn.set_sensitive(False)
            pause_btn.set_active(False)
            if code not in (0, None) and "Error:" not in (status.get_text() or ""):
                status.set_text("Capture stopped.")
            elif not (status.get_text() or "").startswith("Error"):
                status.set_text("Stopped.")
            return False
        GLib.idle_add(_done)

    def _stop(*_a) -> None:
        state["gen"] += 1
        proc = state.get("proc")
        state["proc"] = None
        state["running"] = False
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except OSError:
                    pass
        start_btn.set_sensitive(True)
        stop_btn.set_sensitive(False)
        pause_btn.set_sensitive(False)
        pause_btn.set_active(False)
        status.set_text("Stopped.")

    def _start(*_a) -> None:
        if state["running"]:
            return
        password = _ask_sudo_password(
            "Enter your sudo password to capture network traffic.",
            confirm="Start",
        )
        if not password:
            return
        script = _nettop_script()
        if not os.path.isfile(script):
            status.set_text("Missing hyprcore_nettop.py")
            return
        argv = [
            "sudo",
            "-S",
            "-p",
            "",
            "python3",
            script,
            "probe",
            "--interval",
            "2",
        ]
        if zero_btn.get_active():
            argv.append("--filter-zero")
        if not resolve_btn.get_active():
            argv.append("--no-resolve")
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            status.set_text(f"Could not start: {exc}")
            return
        try:
            assert proc.stdin is not None
            proc.stdin.write(password + "\n")
            proc.stdin.flush()
            proc.stdin.close()
        except OSError:
            proc.kill()
            status.set_text("Could not send password.")
            return
        state["gen"] += 1
        gen = state["gen"]
        state["proc"] = proc
        state["running"] = True
        state["paused"] = False
        start_btn.set_sensitive(False)
        stop_btn.set_sensitive(True)
        pause_btn.set_sensitive(True)
        pause_btn.set_active(False)
        status.set_text("Capturing…")
        store.clear()
        threading.Thread(target=_reader, args=(gen, proc), daemon=True).start()

    def _pause_toggled(btn: Gtk.ToggleButton) -> None:
        state["paused"] = btn.get_active()
        if state["paused"]:
            status.set_text("Paused — capture still running.")
        elif state["running"]:
            status.set_text("Capturing…")

    def _on_destroy(*_a) -> None:
        _stop()

    start_btn.connect("clicked", _start)
    stop_btn.connect("clicked", _stop)
    pause_btn.connect("toggled", _pause_toggled)
    box.connect("destroy", _on_destroy)
    return box


_ROTATIONS = (
    (0, "Normal"),
    (1, "90°"),
    (2, "180°"),
    (3, "270°"),
)


def _logical_size(mon: dict) -> tuple[int, int]:
    """Size in the layout, after scale and rotation. Hyprland y grows downward."""
    scale = float(mon.get("scale") or 1) or 1.0
    width = max(1, int(round(float(mon.get("width") or 1) / scale)))
    height = max(1, int(round(float(mon.get("height") or 1) / scale)))
    if int(mon.get("transform") or 0) in (1, 3, 5, 7):
        width, height = height, width
    return width, height


def _mode_spec(text: str) -> str:
    return (text or "").replace("Hz", "").strip()


def _monitor_lua(mon: dict, spec: str, x: int, y: int, scale: str) -> str:
    """Lua monitor rule for Hyprland 0.55+. keyword monitor is gone."""
    name = str(mon.get("name") or "").replace('"', '\\"')
    transform = int(mon.get("transform") or 0)
    parts = [
        f'output = "{name}"',
        f'mode = "{spec}"',
        f'position = "{x}x{y}"',
        f"scale = {scale}",
    ]
    if transform:
        parts.append(f"transform = {transform}")
    return "hl.monitor({ " + ", ".join(parts) + " })"


def _hypr_eval(code: str, timeout: float = 4) -> tuple[bool, str]:
    ok, out = _run(["hyprctl", "eval", code], timeout=timeout)
    text = (out or "").strip()
    if not ok:
        return False, text
    if text.lower() in ("", "ok"):
        return True, text
    return False, text


def _write_monitors_lua_file(mons: list) -> None:
    """Persist named outputs as monitors.lua so reload keeps rotation."""
    lines = [
        "-- Generated by Displays settings. Named outputs only.",
        "-- Do not use preferred,auto — reload would drop rotation.",
        "",
    ]
    for mon in mons:
        name = str(mon.get("name") or "")
        if not name:
            continue
        if mon.get("disabled"):
            lines.append(f'hl.monitor({{ output = "{name}", disabled = true }})')
            continue
        spec = f'{int(mon.get("width") or 0)}x{int(mon.get("height") or 0)}@{float(mon.get("refreshRate") or 60):.0f}'
        pos = f'{int(mon.get("x") or 0)}x{int(mon.get("y") or 0)}'
        scale = f'{float(mon.get("scale") or 1):.2g}'
        parts = [
            f'output = "{name}"',
            f'mode = "{spec}"',
            f'position = "{pos}"',
            f'scale = {scale}',
        ]
        transform = int(mon.get("transform") or 0)
        if transform:
            parts.append(f"transform = {transform}")
        mirror = mon.get("mirror")
        if mirror and mirror != "none":
            parts.append(f'mirror = "{mirror}"')
        lines.append("hl.monitor({ " + ", ".join(parts) + " })")
    text_out = "\n".join(lines) + "\n"
    seen: set[str] = set()
    for path_s in (
        os.path.expanduser("~/.config/hypr/monitors.lua"),
        os.path.expanduser("~/configs/hypr/monitors.lua"),
    ):
        real = os.path.realpath(path_s)
        if real in seen:
            continue
        seen.add(real)
        folder = os.path.dirname(path_s)
        if not os.path.isdir(folder):
            continue
        with open(path_s, "w", encoding="utf-8") as fh:
            fh.write(text_out)



def _map_view(mons: list, width: int, height: int, pad: float = 18.0) -> dict:
    if not mons or width < 40 or height < 40:
        return {"ok": False}
    sizes = [_logical_size(m) for m in mons]
    min_x = min(int(m.get("x") or 0) for m in mons)
    min_y = min(int(m.get("y") or 0) for m in mons)
    span_w = max(int(m.get("x") or 0) + sizes[i][0] for i, m in enumerate(mons)) - min_x
    span_h = max(int(m.get("y") or 0) + sizes[i][1] for i, m in enumerate(mons)) - min_y
    span_w = max(span_w, 1)
    span_h = max(span_h, 1)
    scale = min((width - pad * 2) / span_w, (height - pad * 2) / span_h)
    scale = max(scale, 0.0001)
    used_w = span_w * scale
    used_h = span_h * scale
    return {
        "ok": True,
        "min_x": min_x,
        "min_y": min_y,
        "scale": scale,
        "ox": (width - used_w) / 2,
        "oy": (height - used_h) / 2,
    }


def _map_rect(mon: dict, view: dict) -> tuple[float, float, float, float]:
    lw, lh = _logical_size(mon)
    x = view["ox"] + (int(mon.get("x") or 0) - view["min_x"]) * view["scale"]
    y = view["oy"] + (int(mon.get("y") or 0) - view["min_y"]) * view["scale"]
    return x, y, lw * view["scale"], lh * view["scale"]


def _snap_monitor(mons: list, idx: int) -> None:
    """Dock the dragged display against the nearest neighbor edge, keeping the slide axis."""
    if idx < 0 or idx >= len(mons) or len(mons) < 2:
        return
    mon = mons[idx]
    lw, lh = _logical_size(mon)
    best = None
    for other_i, other in enumerate(mons):
        if other_i == idx:
            continue
        ow, oh = _logical_size(other)
        ox, oy = int(other.get("x") or 0), int(other.get("y") or 0)
        limit = max(180, int(min(lw, lh, ow, oh) * 0.4))
        for nx, ny in (
            (ox + ow, int(mon.get("y") or 0)),
            (ox - lw, int(mon.get("y") or 0)),
            (int(mon.get("x") or 0), oy + oh),
            (int(mon.get("x") or 0), oy - lh),
        ):
            dist = abs(nx - int(mon.get("x") or 0)) + abs(ny - int(mon.get("y") or 0))
            if dist > limit:
                continue
            if best is None or dist < best[0]:
                best = (dist, nx, ny)
    if best:
        mon["x"], mon["y"] = best[1], best[2]


def displays_page() -> Gtk.Widget:
    box = _page()
    status = _note("Reading monitors…")
    box.pack_start(status, False, False, 0)
    hint = _note("Drag a display. Set rotation, then Apply. Edges snap when you let go.")
    box.pack_start(hint, False, False, 0)

    canvas = Gtk.DrawingArea()
    canvas.set_size_request(-1, 280)
    canvas.set_hexpand(True)
    canvas.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON_RELEASE_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
        | Gdk.EventMask.BUTTON1_MOTION_MASK
    )
    box.pack_start(canvas, False, False, 0)

    rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.pack_start(rows_box, False, False, 0)
    apply_btn = _button("Apply")
    box.pack_start(apply_btn, False, False, 0)
    state: dict = {"mons": [], "editors": [], "sel": -1, "drag": -1, "view": None, "paint": {}}

    def _cursor(name: str) -> None:
        window = canvas.get_window()
        if window is None:
            return
        window.set_cursor(Gdk.Cursor.new_from_name(canvas.get_display(), name))

    def _view() -> dict:
        if state["drag"] >= 0 and state.get("view"):
            return state["view"]
        return _map_view(state["mons"], canvas.get_allocated_width(), canvas.get_allocated_height())

    def _sync_pos() -> None:
        for mon, _mode, _scale, _rot, pos_lbl in state.get("editors") or []:
            pos_lbl.set_text(f"{int(mon.get('x') or 0)}, {int(mon.get('y') or 0)}")

    def _hit(px: float, py: float) -> int:
        view = _view()
        if not view.get("ok"):
            return -1
        for index in range(len(state["mons"]) - 1, -1, -1):
            x, y, w, h = _map_rect(state["mons"][index], view)
            if x <= px <= x + w and y <= py <= y + h:
                return index
        return -1

    def _draw(_widget, cr: cairo.Context) -> bool:
        width = canvas.get_allocated_width()
        height = canvas.get_allocated_height()
        paint = state.get("paint") or {}
        bg = paint.get("bg", (0.08, 0.08, 0.08))
        fg = paint.get("fg", (0.92, 0.92, 0.9))
        fills = paint.get("fills") or [(0.35, 0.45, 0.7)]
        cr.save()
        try:
            import hyprcore_choice_dialog as choice

            choice._rounded_rect(cr, 0, 0, width, height, 12)
            cr.clip()
        except Exception:
            pass
        cr.set_source_rgb(*(c * 0.72 for c in bg))
        cr.paint()
        mons = state["mons"]
        view = _view()
        if not view.get("ok"):
            cr.restore()
            return False
        for index, mon in enumerate(mons):
            x, y, w, h = _map_rect(mon, view)
            fill = fills[index % len(fills)]
            if mon.get("disabled"):
                fill = _mix(fill, bg, 0.55)
            _rounded(cr, x, y, w, h, 10)
            cr.set_source_rgb(*fill)
            cr.fill()
            selected = index == state["sel"]
            cr.set_source_rgb(*(fg if selected else _mix(fill, fg, 0.35)))
            cr.set_line_width(2.5 if selected else 1.0)
            _rounded(cr, x + 1, y + 1, max(1, w - 2), max(1, h - 2), 9)
            cr.stroke()
            name = str(mon.get("name") or "")
            lw, lh = _logical_size(mon)
            if h >= 64 and w >= 72:
                name_layout = _pango_layout(cr, name, 13, True)
                size_layout = _pango_layout(cr, f"{lw}×{lh}", 11, False)
                nw, nh = name_layout.get_pixel_size()
                _sw, sh = size_layout.get_pixel_size()
                block = nh + 4 + sh
                spots = (
                    (x + (w - nw) / 2, y + (h - block) / 2, name_layout),
                    (x + (w - _sw) / 2, y + (h - block) / 2 + nh + 4, size_layout),
                )
            else:
                name_layout = _pango_layout(cr, name, 12, True)
                nw, nh = name_layout.get_pixel_size()
                spots = ((x + (w - nw) / 2, y + (h - nh) / 2, name_layout),)
            cr.set_source_rgba(0, 0, 0, 0.80)
            for sx, sy, layout in spots:
                cr.move_to(sx + 1, sy + 1)
                PangoCairo.show_layout(cr, layout)
            cr.set_source_rgb(*fg)
            for sx, sy, layout in spots:
                cr.move_to(sx, sy)
                PangoCairo.show_layout(cr, layout)
        cr.restore()
        return False

    def _press(_widget, event) -> bool:
        if event.button != 1:
            return False
        index = _hit(event.x, event.y)
        state["sel"] = index
        if index < 0:
            state["drag"] = -1
            _cursor("default")
            canvas.queue_draw()
            return True
        view = _map_view(state["mons"], canvas.get_allocated_width(), canvas.get_allocated_height())
        state["view"] = view
        state["drag"] = index
        x, y, _w, _h = _map_rect(state["mons"][index], view)
        state["off"] = (event.x - x, event.y - y)
        _cursor("grabbing")
        canvas.queue_draw()
        return True

    def _motion(_widget, event) -> bool:
        if state["drag"] < 0:
            _cursor("grab" if _hit(event.x, event.y) >= 0 else "default")
            return False
        view = state.get("view") or {}
        if not view.get("ok"):
            return True
        mon = state["mons"][state["drag"]]
        offx, offy = state.get("off") or (0, 0)
        left = event.x - offx
        top = event.y - offy
        mon["x"] = int(round(view["min_x"] + (left - view["ox"]) / view["scale"]))
        mon["y"] = int(round(view["min_y"] + (top - view["oy"]) / view["scale"]))
        _sync_pos()
        canvas.queue_draw()
        return True

    def _release(_widget, event) -> bool:
        if event.button != 1 or state["drag"] < 0:
            return False
        index = state["drag"]
        _snap_monitor(state["mons"], index)
        state["drag"] = -1
        state["view"] = None
        _sync_pos()
        name = str(state["mons"][index].get("name") or "")
        status.set_text(f"{name}  ·  {int(state['mons'][index].get('x') or 0)}, {int(state['mons'][index].get('y') or 0)}")
        _cursor("default")
        canvas.queue_draw()
        return True

    canvas.connect("draw", _draw)
    canvas.connect("button-press-event", _press)
    canvas.connect("motion-notify-event", _motion)
    canvas.connect("button-release-event", _release)

    def _load() -> None:
        for child in list(rows_box.get_children()):
            rows_box.remove(child)
        ok, out = _run(["hyprctl", "monitors", "all", "-j"], timeout=4)
        if not ok or not out:
            status.set_text(out or "hyprctl is not available")
            return
        try:
            mons = json.loads(out)
        except json.JSONDecodeError:
            status.set_text("Could not read monitor list")
            return
        state["mons"] = mons
        state["sel"] = 0 if mons else -1
        state["drag"] = -1
        state["view"] = None
        try:
            import hyprcore_choice_dialog as choice

            chrome = choice._theme_chrome()
            profile = choice._active_profile() or {}
            palette = [c for c in (profile.get("palette") or []) if isinstance(c, str)]
        except Exception:
            chrome = {"bg": "#1c1c1c", "fg": "#eeeeee", "accent": "#8ab4f8"}
            palette = []
        bg = _rgb(chrome["bg"])
        fg = _rgb(chrome.get("text") or "#ffffff")
        fills = []
        for hex_color in [chrome.get("accent") or "#8ab4f8", *palette]:
            rgb = _rgb(str(hex_color))
            if abs(_luminance(rgb) - _luminance(bg)) < 0.08:
                continue
            fills.append(rgb)
        if not fills:
            fills = [_rgb("#8ab4f8")]
        state["paint"] = {"bg": bg, "fg": fg, "fills": fills}
        status.set_text(f"{len(mons)} display" + ("s" if len(mons) != 1 else ""))
        editors = []
        for mon in mons:
            name = str(mon.get("name") or "")
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            title = Gtk.Label(label=name, xalign=0.0)
            title.get_style_context().add_class("hyprcore-row-title")
            card.pack_start(title, False, False, 0)
            desc = str(mon.get("description") or "")
            if desc:
                card.pack_start(_note(desc), False, False, 0)
            pos_lbl = _note(f"{int(mon.get('x') or 0)}, {int(mon.get('y') or 0)}")
            card.pack_start(pos_lbl, False, False, 0)
            mode = Gtk.ComboBoxText()
            current = f"{mon.get('width')}x{mon.get('height')}@{float(mon.get('refreshRate') or 60):.0f}"
            modes = [str(item) for item in (mon.get("availableModes") or [])] or [current]
            if current not in modes:
                modes.insert(0, current)
            for item in modes:
                mode.append_text(item)
            mode.set_active(modes.index(current) if current in modes else 0)
            scale = Gtk.SpinButton.new_with_range(0.5, 3.0, 0.1)
            scale.set_digits(2)
            scale.set_value(float(mon.get("scale") or 1))
            scale.set_numeric(True)

            def _on_mode(widget, target=mon) -> None:
                spec = (widget.get_active_text() or "").strip()
                if "x" in spec and "@" in spec:
                    wh, hz = spec.split("@", 1)
                    w_s, h_s = wh.split("x", 1)
                    try:
                        target["width"] = int(w_s)
                        target["height"] = int(h_s)
                        target["refreshRate"] = float(hz)
                    except ValueError:
                        return
                    canvas.queue_draw()

            def _on_scale(widget, target=mon) -> None:
                target["scale"] = widget.get_value()
                canvas.queue_draw()

            rot = Gtk.ComboBoxText()
            rot_ids = [value for value, _label in _ROTATIONS]
            for _value, label in _ROTATIONS:
                rot.append_text(label)
            current_rot = int(mon.get("transform") or 0)
            if current_rot not in rot_ids:
                current_rot = current_rot % 4
            rot.set_active(rot_ids.index(current_rot) if current_rot in rot_ids else 0)
            mon["transform"] = rot_ids[rot.get_active()] if rot.get_active() >= 0 else 0

            def _on_rot(widget, target=mon) -> None:
                index = widget.get_active()
                if index < 0:
                    return
                target["transform"] = rot_ids[index]
                canvas.queue_draw()

            mode.connect("changed", _on_mode)
            scale.connect("value-changed", _on_scale)
            rot.connect("changed", _on_rot)
            for label, widget in (
                ("Resolution", mode),
                ("Scale", scale),
                ("Rotation", rot),
            ):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                row.get_style_context().add_class("hyprcore-pref-row")
                cap = Gtk.Label(label=label, xalign=0.0)
                cap.set_width_chars(12)
                cap.get_style_context().add_class("hyprcore-row-title")
                cap.override_font(Pango.FontDescription("Inter 14"))
                widget.set_hexpand(True)
                widget.set_valign(Gtk.Align.CENTER)
                widget.set_size_request(-1, 36)
                widget.override_font(Pango.FontDescription("Inter 14"))
                child = widget.get_child() if hasattr(widget, "get_child") else None
                if child is not None:
                    child.override_font(Pango.FontDescription("Inter 14"))
                row.pack_start(cap, False, False, 0)
                row.pack_start(widget, True, True, 0)
                card.pack_start(row, False, False, 0)
            rows_box.pack_start(card, False, False, 0)
            editors.append((mon, mode, scale, rot, pos_lbl))
        state["editors"] = editors
        rows_box.show_all()
        canvas.queue_draw()

    def _apply(*_a) -> None:
        written = []
        for mon, mode, scale, rot, _pos in state.get("editors") or []:
            name = str(mon.get("name") or "")
            spec = _mode_spec(mode.get_active_text() or "")
            x = int(mon.get("x") or 0)
            y = int(mon.get("y") or 0)
            sc = f"{scale.get_value():.2g}"
            rot_ids = [value for value, _label in _ROTATIONS]
            if rot.get_active() >= 0:
                mon["transform"] = rot_ids[rot.get_active()]
            ok, out = _hypr_eval(_monitor_lua(mon, spec, x, y, sc), timeout=4)
            if not ok:
                status.set_text(out or f"Could not apply {name}")
                return
            mon["x"] = x
            mon["y"] = y
            mon["scale"] = scale.get_value()
            if "x" in spec and "@" in spec:
                wh, hz = spec.split("@", 1)
                w, h = wh.split("x", 1)
                try:
                    mon["width"] = int(float(w))
                    mon["height"] = int(float(h))
                    mon["refreshRate"] = float(hz)
                except ValueError:
                    pass
            written.append(mon)
        try:
            _write_monitors_lua_file(written)
        except OSError as err:
            status.set_text(f"Applied live, but could not save monitors.lua: {err}")
            return
        try:
            sys.path.insert(0, "/usr/local/lib/hyprcore/hypr-settings")
            from monitor_profiles import write_monitors_lua, save_profile, profile_key

            write_monitors_lua(written, use_edid=False)
            save_profile(profile_key(written), written, use_edid=False)
        except Exception:
            pass
        _sync_pos()
        canvas.queue_draw()
        status.set_text("Applied")

    apply_btn.connect("clicked", _apply)
    _load()
    return box


_SILENT_OGA = b'OggS\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00\x9e\x97\x92\xfd\x00\x00\x00\x00\xdf)\xa6\xb9\x01\x1e\x01vorbis\x00\x00\x00\x00\x01D\xac\x00\x00\x00\x00\x00\x00\x80\xbb\x00\x00\x00\x00\x00\x00\xb8\x01OggS\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x9e\x97\x92\xfd\x01\x00\x00\x00\x8a\xbdP\x1d\x0f@\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff2\x03vorbis\r\x00\x00\x00Lavf63.16.100\x01\x00\x00\x00\x1f\x00\x00\x00encoder=Lavc63.24.100 libvorbis\x01\x05vorbis\x1fBCV\x01\x00\x00\x01\x00\x18cT)F\x99R\xd2J\x89\x19s\x941F\x99b\x92J\x89\xa5\x84\x16BH\x9ds\x14S\xa99\xd7\x9ck\xac\xb9\xb5 \x84\x10\x1aSP)\x05\x99R\x8eRi\x19c\x90)\x05\x99R\x10KI%t\x12:\'\x9dc\x10[I\xc1\xd6\x98k\x8bA\xb6\x1c\x84\r\x9aRL)\xc4\x94R\x8aB\x08\x19S\x8c)\xc5\x94RJB\x07%t\x0e:\xe6\x1cS\x8eJ(A\xb8\x9cs\xab\xb5\x96\x96c\x8b\xa9t\x92J\xe7$dLBH)\x85\x92J\x07\xa5SNBH5\x96\xd6R)\x1dsRRjA\xe8 \x84\x10B\xb6 \x84\r\x82\xd0\x90U\x00\x00\x01\x00\xc0@\x10\x1a\xb2\n\x00P\x00\x00\x10\x8a\xa1\x18\x8a\x02\x84\x86\xac\x02\x002\x00\x00\x04\xa0(\x8e\xe2(\x8e#9\x92cI\x16\x10\x1a\xb2\n\x00\x00\x02\x00\x10\x00\x00\xc0p\x14I\x91\x14\xc9\xb1$K\xd2,K\xd3DQU}\xd56UU\xf6u]\xd7u]\xd7u 4d\x15\x00\x00\x01\x00@H\xa7\x99\xa5\x1a \xc2\x0cd\x18\x08\rY\x05\x00 \x00\x00\x00F(\xc2\x10\x03BCV\x01\x00\x00\x01\x00\x00b(9\x88&\xb4\xe6|s\x8e\x83f9h*\xc5\xe6tp"\xd5\xe6In*\xe6\xe6\x9cs\xce9\'\x9bs\xc68\xe7\x9cs\x8arf1h&\xb4\xe6\x9cs\x12\x83f)h&\xb4\xe6\x9cs\x9e\xc4\xe6Ak\xaa\xb4\xe6\x9cs\xc69\xa7\x83qF\x18\xe7\x9cs\x9a\xb4\xe6Aj6\xd6\xe6\x9cs\x16\xb4\xa69j.\xc5\xe6\x9cs"\xe5\xe6Im.\xd5\xe6\x9cs\xce9\xe7\x9cs\xce9\xe7\x9cs\xaa\x17\xa7spN8\xe7\x9cs\xa2\xf6\xe6ZnB\x17\xe7\x9cs>\x19\xa7{sB8\xe7\x9cs\xce9\xe7\x9cs\xce9\xe7\x9cs\x82\xd0\x90U\x00\x00\x10\x00\x00A\x186\x86q\xa7 H\x9f\xa3\x81\x18E\x88i\xc8\xa4\x07\xdd\xa3\xc3$h\x0cr\n\xa9G\xa3\xa3\x91R\xea \x94T\xc6I)\x9d 4d\x15\x00\x00\x08\x00\x00!\x84\x14RH!\x85\x14RH!\x85\x14R\x88!\x86\x18b\xc8)\xa7\x9c\x82\n*\xa9\xa4\xa2\x8a2\xca,\xb3\xcc2\xcb,\xb3\xcc2\xeb\xb0\xb3\xce:\xec0\xc4\x10C\x0c\xad\xb4\x12KM\xb5\xd5Xc\xad\xb9\xe7\x9ck\x0e\xd2Zi\xad\xb5\xd6J)\xa5\x94RJ)\x08\rY\x05\x00\x80\x00\x00\x10\x08\x19d\x90AF!\x85\x14R\x88!\xa6\x9cr\xca)\xa8\xa0\x02BCV\x01\x00\x80\x00\x00\x02\x00\x00\x00<\xc9sDGtDGtDGtDGtD\xc7s<G\x94DI\x94DI\xb4L\xcb\xd4LO\x15U\xd5\x95][\xd6e\xdd\xf6ma\x17v\xdd\xf7u\xdf\xf7u\xe3\xd7\x85aY\x96eY\x96eY\x96eY\x96eY\x96eY\x82\xd0\x90U\x00\x00\x08\x00\x00\x80\x10B\x08!\x85\x14RH!\xa5\x18c\xcc1\xe7\xa0\x93PB 4d\x15\x00\x00\x08\x00 \x00\x00\x00\xc0Q\x1c\xc5q$Gr$\xc9\x92,I\x934K\xb3<\xcd\xd3<M\xf4DQ\x14M\xd3TEWtE\xdd\xb4E\xd9\x94M\xd7tM\xd9tUY\xb5]Y\xb6m\xd9\xd6m_\x96m\xdf\xf7}\xdf\xf7}\xdf\xf7}\xdf\xf7}\xdf\xf7u\x1d\x08\rY\x05\x00H\x00\x00\xe8H\x8e\xa4H\x8a\xa4H\x8e\xe38\x92$\x01\xa1!\xab\x00\x00\x19\x00\x00\x01\x00(\x8a\xa38\x8e\xe3H\x92$I\x96\xa4I\x9e\xe5Y\xa2fj\xa6gz\xaa\xa8\x02\xa1!\xab\x00\x00@\x00\x00\x01\x00\x00\x00\x00\x00(\x9a\xe2)\xa6\xe2)\xa2\xe29\xa2#J\xa2eZ\xa2\xa6j\xae(\x9b\xb2\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba\xae\xeb\xba.\x10\x1a\xb2\n\x00\x90\x00\x00\xd0\x91\x1c\xc9\x91\x1cI\x91\x14I\x91\x1c\xc9\x01BCV\x01\x002\x00\x00\x02\x00p\x0c\xc7\x90\x14\xc9\xb1,K\xd3<\xcd\xd3<M\xf4DO\xf4LO\x15]\xd1\x05BCV\x01\x00\x80\x00\x00\x02\x00\x00\x00\x00\x000$\xc3R,Gs4I\x94TK\xb5TM\xb5TK\x15UOUUUUUUUUUUUUUUUUUUUUUUUUUUUUUUUUU5M\xd34M 4d%\x00\x00\x04\x00\xc0b\x8d\xc1\xe5 !%%\xe5\xde\x10\xc2\x10\x93\x9e1&!\xb5^!\x04\x91\x92\xde1\x06\x15\x83\x9e2\xa2\x0cr\xdeB\xe3\x10\x83\x1e\x08\rY\x11\x00D\x01\x00\x00\xc6 \xc7\x10s\xc89G\xa9\x93\x129\xe7\xa8t\x94\x1a\xe7\x1c\xa5\x8eRg)\xc5\x98b\xcd(\x95\xd8R\xac\x8ds\x8eRG\xad\xa3\x94b,-v\x94R\x8d\xa9\xc6\x02\x00\x00\x02\x1c\x00\x00\x02,\x84BCV\x04\x00Q\x00\x00\x841H)\xa4\x14b\x8c9\xa7\x9cC\x8c)\xe7\x98s\x861\xe6\x1cs\x8e9\xe7\xa0tR*\xe7\x9ctNJ\xc4\x18s\x8e9\xa7\x9csR:\'\x95sNJ\'\xa1\x00\x00\x80\x00\x07\x00\x80\x00\x0b\xa1\xd0\x90\x15\x01@\x9c\x00\x80A\x92<O\xf24Q\x944O\x14ESt]Q4]\xd7\xf2<\xd5\xf4LSU=\xd1TUSUm\xd9TUY\x96<\xcf4=\xd3TU\xcf4U\xd5TUY6UU\x96EU\xd5m\xd3uu\xdbtU\xdd\x96m\xdb\xf7][\x16vQUm\xddT]\xdb7U\xd7\xf6]\xd9\xf6}Y\xd6uc\xf2<U\xf5L\xd3u=\xd3te\xd5um[u]]\xf7LS\x96M\xd7\x95e\xd3um\xdb\x95e]we\xd9\xf75\xd3t]\xd3Ue\xd9t]\xd9veW\xb7]Y\xf6}\xd3u\x85\xdf\x95e_WeY\x18v]\xf7\x85[\xd7\x95\xe5t]\xddWeW7VY\xf6}[\xd7\x85\xe1\xd6ua\x99<OU=\xd3t]\xcf4]Wu]_W]\xd7\xd65\xd3\x94e\xd3um\xd9T]Yve\xd9\xf7]W\xd6u\xcf4e\xd9t]\xdb6]W\x96]Y\xf6}W\x96u\xddt]_WeY\xf8UW\xf6uY\xd7\x95\xe1\xd6m\xe17]\xd7\xf7UY\xf6\x85W\x96u\xe1\xd6ua\xb9u]\x18>U\xf5}Sv\x85\xe1te\xdf\xd7\x85\xdfYn]8\x96\xd1u}a\x95m\xe1XeY9~\xe1X\x96\xdd\xf7\x95et]_Xm\xd9\x18VY\x16\x86_\xf8\x9d\xe5\xf6}\xe3xu]\x19n\xdd\xe7\xcc\xba\xef\x0c\xc7\xef\xa4\xfb\xca\xd3\xd5mc\x99}\xddYf_w\x8e\xe1\x18:\xbf\xf0\xe3\xa9\xaa\xaf\x9b\xae+\x0c\xa7,\x0b\xbf\xed\xeb\xc6\xb3\xfb\xbe\xb2\x8c\xae\xeb\xfb\xaa,\x0b\xbf*\xdb\xc2\xb1\xeb\xbe\xf3\xfc\xbe\xb0,\xa3\xec\xfa\xc2j\xcb\xc2\xb0\xda\xb61\xdc\xben,\xbfp\x1c\xcbk\xeb\xca1\xeb\xbeQ\xb6u|_x\n\xc3\xf3tu]yf]\xc7\xf6ut\xe3G8~\xca\x00\x00\x80\x01\x07\x00\x80\x00\x13\xca@\xa1!+\x02\x808\x01\x00\x8f$\x89\xa2dY\xa2(Y\x96(\x8a\xa6\xe8\xba\xa2h\xba\xae\xa4i\xa6\xa9i\x9eiZ\x9ag\x9a\xa6i\xaa\xb2)\x9a\xae,i\x9aiZ\x9ef\x9a\x9a\xa7\x99\xa6h\x9a\xaek\x9a\xa6\xac\x8a\xa6)\xcb\xa6j\xca\xb2i\x9a\xb2\xec\xba\xb2m\xbb\xael\xdb\xa2i\xca\xb2i\x9a\xb2l\x9a\xa6,\xbb\xb2\xab\xdb\xae\xec\xea\xba\xa4Y\xa6\xa9y\x9eij\x9eg\x9a\xa6j\xca\xb2i\x9a\xae\xaby\x9ejz\x9eh\xaa\x9e(\xaa\xaaj\xaa\xaa\xad\xaa\xaa,[\x9eg\x9a\x9a\xe8\xa9\xa6\'\x8a\xaaj\xaa\xa6\xad\x9a\xaa*\xcb\xa6\xaa\xda\xb2i\xaa\xb6l\xaa\xaam\xbb\xaa\xec\xfa\xb2m\xeb\xbai\xaa\xb2m\xaa\xa6-\x9b\xaaj\xdb\xae\xec\xea\xb2,\xdb\xba/i\x9aij\x9eg\x9a\x9a\xe7\x99\xa6i\x9a\xb2l\x9a\xaa+[\x9e\xa7\x9a\x9e(\xaa\xaa\xe6\x89\xa6j\xaa\xaa,\x9b\xa6\xaa\xca\x96\xe7\x99\xaa\'\x8a\xaa\xea\x89\x9ek\x9a\xaa*\xcb\xa6j\xda\xaai\x9a\xb6l\xaa\xaa-\x9b\xa6*\xcb\xaem\xfb\xbe\xeb\xca\xb2n\xaa\xaal\x9b\xaaj\xeb\xa6j\xca\xb2l\xcb\xbe\xef\xca\xaa\xee\x8a\xa6)\xcb\xa6\xaa\xda\xb2i\xaa\xb2-\xdb\xb2\xef\xcb\xb2\xac\xfb\xa2i\xca\xb2i\xaa\xb2m\xaa\xaa.\xcb\xb2m\x1b\xb3l\xfb\xbah\x9a\xb2m\xaa\xa6-\x9b\xaa*\xdb\xb2-\xfb\xba,\xdb\xba\xef\xca\xaeo\xab\xaa\xac\xeb\xb2-\xfb\xba\xee\xfa\xaep\xeb\xba0\xbc\xb2l\xfb\xaa\xac\xfa\xba+\xdb\xbao\xeb2\xdb\xf6}D\xd3\x94eS5m\xdbTUYve\xd9\xf6e\xdb\xf6}\xd14m[UU[6M\xd5\xb6eY\xf6}Y\xb6ma4M\xd96UU\xd6M\xd5\xb4mY\x96ma\xb6e\xe1ve\xd9\xb7e[\xf6u\xd7\x95u_\xd7}\xe3\xd7e\xdd\xe6\xba\xb2\xed\xcb\xb2\xad\xfb\xaa\xab\xfa\xb6\xee\xfb\xc2p\xeb\xae\xf0\n\x00\x00\x18p\x00\x00\x080\xa1\x0c\x14\x1a\xb2\x12\x00\x88\x02\x00\x00\x8ca\x8c1\x08\x8dR\xce9\x07\xa1Q\xca9\xe7 d\xceA\x08!\x95\xcc9\x08!\x94\x929\x07\xa1\x94\x942\xe7 \x94\x92R\x08\xa1\x94\x94Z\x0b!\x94\x94Rk\x05\x00\x00\x148\x00\x00\x04\xd8\xa0)\xb18@\xa1!+\x01\x80T\x00\x00\x83\xe3X\x96\xe7\x99\xa2j\xda\xb2cI\x9e\'\x8a\xaa\xa9\xaa\xb6\xedH\x96\xe7\x89\xa2i\xaa\xaam[\x9e\'\x8a\xa6\xa9\xaa\xae\xeb\xeb\x9a\xe7\x89\xa2i\xaa\xaa\xeb\xea\xbah\x9a\xa6\xa9\xaa\xae\xeb\xba\xba.\x9a\xa2\xa9\xaa\xaa\xeb\xba\xb2\xae\x9b\xa6\xaa\xaa\xae+\xbb\xb2\xec\xeb\xa6\xaa\xaa\xaa\xeb\xca\xae,\xfb\xc2\xaa\xba\xae+\xcb\xb2m\xeb\xc2\xb0\xaa\xae\xeb\xca\xb2l\xdb\xb6o\xdc\xba\xae\xeb\xbe\xef\xfb\xc2\x91\xad\xeb\xba.\xfc\xc21\x0cG\x01\x00\xe0\t\x0e\x00@\x056\xac\x8epR4\x16Xh\xc8J\x00 \x03\x00\x800\x06!\x83\x10B\x06!\x84\x90RJ!\xa5\x94\x12\x00\x000\xe0\x00\x00\x10`B\x19(4dE\x00\x10\'\x00\x00\x18C)\xa4\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RH)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ\xa9\xa4\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\x95RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94RJ)\xa5\x94R\n\x00\x90\x8ap\x00\x90z0\xa1\x0c\x14\x1a\xb2\x12\x00H\x05\x00\x00\x8cQJ)\xc6\x9c\x83\x101\xe6\x18c\xd0I()b\xcc9\xc6\x1c\x94\x92R\xe5\x1c\x84\x10Ri-\xb7\xca9\x08!\xa4\xd4Rm\x99sRZ\x8b1\xe6\x183\xe7\xa4\xa4\x14[\xcd9\x87RR\x8b\xb1\xe6\x9ak\xee\xa4\xb4Vk\xae5\xe7ZZ\xab5\xd7\x9cs\xcd\xb9\xb4\x16k\xae9\xd7\x9cs\xcb1\xd7\x9cs\xce9\xe7\x18s\xce9\xe7\x9cs\xce\x05\x00\xe048\x00\x80\x1e\xd8\xb0:\xc2I\xd1X`\xa1!+\x01\x80T\x00\x00\x02\x19\xa5\x18s\xce9\xe8\x10R\x8c9\xe7\x1c\x84\x10"\x85\x18s\xce9\x08!T\x8c9\xe7\x1ct\x10B\xa8\x18s\xcc9\x08!\x84\x909\xe7\x1c\x84\x10B\x08!s\x0e:\xe8 \x84\x10B\x07\x1d\x84\x10B\x08\xa1\x94\xceA\x08!\x84\x10J(!\x84\x10B\x08!\x84\x10:\x08!\x84\x10B\x08!\x84\x10B\x08!\x84RJ\x08!\x84\x10B\t\xa1\x94P\x00\x00`\x81\x03\x00@\x80\r\xab#\x9c\x14\x8d\x05\x16\x1a\xb2\x12\x00\x00\x02\x00\x80\x1c\x96\xa0R\xce\x84A\x8eA\x8f\rA\xcaQ3\rBL9\xd1\x99bNj3\x15S\x909\x10\x9dt\x12\x19jA\xd9^2\x0b\x00\x00\x80 \x00 \xc0\x04\x10\x18 (\xf8B\x08\x881\x00\x00A\x88\xcc\x10\t\x85U\xb0\xc0\xa0\x0c\x1a\x1c\xe6\x01\xc0\x03D\x84D\x00\x90\x98\xa0H\xbb\xb8\x80.\x03\\\xd0\xc5]\x07B\x08B\x10\x82X\x1c@\x01\t88\xe1\x86\'\xde\xf0\x84\x1b\x9c\xa0ST\xea \x00\x00\x00\x00\x00\x0c\x00\xe0\x01\x00\xe0\xa0\x00""\x9a\xab\xb0\xb8\xc0\xc8\xd0\xd8\xe0\xe8\xf0\x08\x00\x00\x00\x00\x00\x16\x00\xf8\x00\x008>\x80\x88\x88\xe6*,.02468:<\x02\x00\x00\x00\x00\x00\x00\x00\x00\x80\x80\x80\x00\x00\x00\x00\x00@\x00\x00\x00\x80\x80OggS\x00\x04\xd7\x19\x00\x00\x00\x00\x00\x00\x9e\x97\x92\xfd\x02\x00\x00\x00mx\xf7;\x08\x01\x01\x01\x01\x01\x01\x01\x01\x00\n\x0e\x0e\x0e\x0e\x0e\x0e'


# Alert sounds come from the freedesktop sound theme. The choice is saved as a
# small user theme that inherits it and swaps only the alert events.
_ALERT_THEME = "hyprcore"
_ALERT_THEME_DIR = Path.home() / ".local" / "share" / "sounds" / _ALERT_THEME
_ALERT_EVENTS = ("bell", "dialog-warning", "dialog-error")
# libcanberra plays event sounds from the "freedesktop" theme unless an app
# picks another one, and GTK on this desktop does not pick one. Overriding the
# alert files in a user freedesktop theme reaches those apps too.
_ALERT_OVERRIDE_DIR = Path.home() / ".local" / "share" / "sounds" / "freedesktop"
_ALERT_MARKER = ".hyprcore-alert"
_ALERT_SOUNDS = (
    ("dialog-warning", "Warning"),
    ("bell", "Bell"),
    ("dialog-error", "Error"),
    ("dialog-information", "Information"),
    ("window-attention", "Attention"),
    ("message", "Message"),
    ("complete", "Complete"),
    ("alarm-clock-elapsed", "Alarm"),
    ("suspend-error", "Failure"),
    ("none", "None"),
)


def _sound_dirs() -> list[Path]:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    dirs = [data_home / "sounds"]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "sounds")
    return dirs


def _theme_sound(theme: str, event: str, seen: tuple = ()) -> Optional[Path]:
    if not theme or theme in seen:
        return None
    for base in _sound_dirs():
        folder = base / theme
        if not (folder / "index.theme").is_file():
            continue
        for ext in (".oga", ".ogg", ".wav"):
            cand = folder / "stereo" / f"{event}{ext}"
            if cand.is_file():
                return cand
        index = configparser.ConfigParser(interpolation=None)
        try:
            index.read(folder / "index.theme", encoding="utf-8")
            parents = index.get("Sound Theme", "Inherits", fallback="")
        except configparser.Error:
            parents = ""
        for parent in [p.strip() for p in parents.split(",") if p.strip()]:
            found = _theme_sound(parent, event, seen + (theme,))
            if found:
                return found
    return None


def _system_sound(event: str) -> Optional[Path]:
    override = (_ALERT_OVERRIDE_DIR / "stereo").resolve()
    for base in _sound_dirs():
        folder = base / "freedesktop" / "stereo"
        if folder.resolve() == override:
            continue
        for ext in (".oga", ".ogg", ".wav"):
            cand = folder / f"{event}{ext}"
            if cand.is_file():
                return cand.resolve()
    return None


def _alert_sound_file(event: str) -> Optional[Path]:
    return _system_sound(event) or _system_sound("bell")


def _current_alert() -> str:
    try:
        text = (_ALERT_THEME_DIR / "alert").read_text(encoding="utf-8").strip()
    except OSError:
        return "dialog-warning"
    if text == "none":
        return ""
    return text if text in {k for k, _ in _ALERT_SOUNDS} else "dialog-warning"


def _gsettings_sound(*args: str) -> None:
    if quick._which("gsettings"):
        quick._run_ok(["gsettings", *args])


def _write_alert_files(stereo: Path, source: Optional[Path]) -> None:
    stereo.mkdir(parents=True, exist_ok=True)
    for name in _ALERT_EVENTS:
        target = stereo / f"{name}.oga"
        if target.is_symlink() or target.exists():
            target.unlink()
        if source is not None:
            target.symlink_to(source)
        else:
            # A missing file falls back to the system theme, so silence needs
            # a real file with no samples in it.
            target.write_bytes(_SILENT_OGA)


def _write_alert_override(event: str, source: Optional[Path]) -> None:
    """Replace the alert sounds in the default theme, or put the originals back."""
    stereo = _ALERT_OVERRIDE_DIR / "stereo"
    marker = _ALERT_OVERRIDE_DIR / _ALERT_MARKER
    if event == "dialog-warning":
        # Warning is the stock alert sound, so the system files can show again.
        if marker.exists():
            for name in _ALERT_EVENTS:
                target = stereo / f"{name}.oga"
                if target.is_symlink() or target.exists():
                    target.unlink()
            marker.unlink()
            for folder in (stereo, _ALERT_OVERRIDE_DIR):
                try:
                    folder.rmdir()
                except OSError:
                    pass
        return
    _ALERT_OVERRIDE_DIR.mkdir(parents=True, exist_ok=True)
    _write_alert_files(stereo, source)
    marker.write_text((event or "none") + "\n", encoding="utf-8")


def _apply_alert(event: str) -> None:
    source = _alert_sound_file(event) if event else None
    _write_alert_files(_ALERT_THEME_DIR / "stereo", source)
    _write_alert_override(event, source)
    (_ALERT_THEME_DIR / "index.theme").write_text(
        "[Sound Theme]\n"
        "Name=hyprCore\n"
        "Comment=Alert sound chosen in Settings\n"
        "Inherits=freedesktop\n"
        "Directories=stereo\n\n"
        "[stereo]\n"
        "OutputProfile=stereo\n",
        encoding="utf-8",
    )
    (_ALERT_THEME_DIR / "alert").write_text((event or "none") + "\n", encoding="utf-8")
    _gsettings_sound("set", "org.gnome.desktop.sound", "theme-name", _ALERT_THEME)
    _gsettings_sound("set", "org.gnome.desktop.sound", "event-sounds", "true")


_ALERT_PLAYER: dict = {"proc": None}


def _play_alert(event: str) -> str:
    """Play an alert sound. Returns an error message, or "" once it is playing."""
    path = _alert_sound_file(event) if event else None
    if path is None:
        return "That sound file is missing."
    player = quick._which("pw-play") or quick._which("paplay")
    if not player:
        return "No sound player found (pw-play or paplay)."
    # The settings hub runs inside a systemd scope that kills detached children
    # when it closes, so the player stays a child and is polled from the UI.
    prev = _ALERT_PLAYER["proc"]
    if prev is not None and prev.poll() is None:
        prev.terminate()
    try:
        proc = subprocess.Popen(
            [player, str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as exc:
        return f"Could not start {os.path.basename(player)}: {exc}"
    _ALERT_PLAYER["proc"] = proc
    try:
        rc = proc.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        return ""
    if rc == 0:
        return ""
    err = (proc.stderr.read() if proc.stderr else "").strip().splitlines()
    return f"Could not play the sound: {err[-1] if err else f'exit {rc}'}"


def sound_page() -> Gtk.Widget:
    box = _page()
    quick.pack_sound_controls(box, quit_on_advanced=False, compact=False)

    box.pack_start(_section("Alert sound"), False, False, 0)
    alert_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    alert = quick._device_combo()
    current = _current_alert()
    for event, label in _ALERT_SOUNDS:
        if event and _alert_sound_file(event) is None:
            continue
        alert.append(event, label)
    alert.set_active_id(current or "none")
    play = _button("Play")

    def _on_alert(c: Gtk.ComboBoxText) -> None:
        choice = c.get_active_id()
        if choice is None:
            return
        event = "" if choice == "none" else choice
        _apply_alert(event)
        play.set_sensitive(bool(event))
        alert_status.set_text(_play_alert(event) if event else "")

    alert.connect("changed", _on_alert)
    play.set_sensitive(bool(current))
    alert_status = _note("")

    def _play_current(*_a) -> None:
        choice = alert.get_active_id() or ""
        alert_status.set_text(_play_alert("" if choice == "none" else choice))

    play.connect("clicked", _play_current)
    alert_row.pack_start(alert, True, True, 0)
    alert_row.pack_start(play, False, False, 0)
    box.pack_start(alert_row, False, False, 0)
    box.pack_start(alert_status, False, False, 0)
    box.pack_start(
        _note("Played for warnings, errors, and the system bell in GTK apps."),
        False,
        False,
        0,
    )

    box.pack_start(_section("Microphone"), False, False, 0)

    def _pct() -> int:
        out = quick._run(["pactl", "get-source-volume", "@DEFAULT_SOURCE@"])
        import re

        m = re.search(r"(\d+)%", out or "")
        return int(m.group(1)) if m else 0

    lbl = Gtk.Label(label=f"{_pct()}%", xalign=1.0)
    lbl.get_style_context().add_class("hyprcore-pct")
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
    scale.set_draw_value(False)
    scale.set_hexpand(True)
    scale.get_style_context().add_class("hyprcore-scale")
    scale.set_value(_pct())

    def _on_scale(s: Gtk.Scale) -> None:
        pct = int(s.get_value())
        lbl.set_text(f"{pct}%")
        quick._run_ok(["pactl", "set-source-volume", "@DEFAULT_SOURCE@", f"{pct}%"])

    scale.connect("value-changed", _on_scale)
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    row.pack_start(scale, True, True, 0)
    row.pack_start(lbl, False, False, 0)
    box.pack_start(row, False, False, 0)
    mute = _button("Mute microphone")

    def _mute(*_a) -> None:
        quick._run_ok(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle"])

    mute.connect("clicked", _mute)
    box.pack_start(mute, False, False, 0)
    return box


def _pack_battery(box: Gtk.Box) -> None:
    status = _note("")
    box.pack_start(status, False, False, 0)
    supply = Path("/sys/class/power_supply")
    bats = sorted(p for p in supply.glob("BAT*") if p.is_dir()) if supply.is_dir() else []
    if not bats:
        status.set_text("No battery. This machine is on external power.")
        return
    bat = bats[0]

    def _read(name: str) -> str:
        try:
            return (bat / name).read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    cap = _read("capacity") or "—"
    state = _read("status") or "—"
    status.set_text(f"{bat.name}  ·  {cap}%  ·  {state}")
    now = _read("energy_now") or _read("charge_now")
    full = _read("energy_full") or _read("charge_full")
    if now and full:
        box.pack_start(_note(f"Charge {now} / {full}"), False, False, 0)
    ok, profile = _run(["powerprofilesctl", "get"], timeout=3)
    if ok and profile:
        box.pack_start(_note(f"Power profile: {profile}"), False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for name in ("power-saver", "balanced", "performance"):
            btn = _button(name)
            btn.connect(
                "clicked",
                lambda *_a, n=name: _run(["powerprofilesctl", "set", n], timeout=4),
            )
            row.pack_start(btn, False, False, 0)
        box.pack_start(row, False, False, 0)


def _desktop_files() -> list[tuple[str, str, frozenset[str]]]:
    """Visible applications, with the MIME types each desktop file claims."""
    found: list[tuple[str, str, frozenset[str]]] = []
    roots = []
    for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if d:
            roots.append(Path(d) / "applications")
    roots.append(Path.home() / ".local/share/applications")
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.glob("*.desktop"):
            if path.name in seen:
                continue
            seen.add(path.name)
            name = path.stem
            mimes: set[str] = set()
            hidden = False
            try:
                section = ""
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("["):
                        section = line.strip()
                        continue
                    if section != "[Desktop Entry]":
                        continue
                    if line.startswith("Name=") and name == path.stem:
                        name = line.split("=", 1)[1].strip() or name
                    elif line.startswith("MimeType="):
                        mimes.update(
                            part.strip()
                            for part in line.split("=", 1)[1].split(";")
                            if part.strip()
                        )
                    elif line.startswith(("NoDisplay=", "Hidden=")):
                        if line.split("=", 1)[1].strip().lower() == "true":
                            hidden = True
            except OSError:
                pass
            if hidden:
                continue
            found.append((path.name, name, frozenset(mimes)))
    found.sort(key=lambda item: item[1].lower())
    return found


def _supports_mime(mimes: frozenset[str], mime: str) -> bool:
    if mime in mimes:
        return True
    major = mime.split("/", 1)[0]
    return bool(major) and f"{major}/*" in mimes


def apps_page() -> Gtk.Widget:
    box = _page()
    box.pack_start(_section("Default applications"), False, False, 0)
    apps = _desktop_files()
    by_id = {filename: title for filename, title, _mimes in apps}
    for label, mime in _APP_CATEGORIES:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cap = Gtk.Label(label=label, xalign=0.0)
        cap.set_width_chars(14)
        combo = Gtk.ComboBoxText()
        combo.set_hexpand(True)
        # Id = desktop file; label = short title only (long "title (file)"
        # strings were stretching the fixed-width settings hub).
        current = ""
        ok, out = _run(["xdg-mime", "query", "default", mime], timeout=3)
        if ok:
            current = out.strip()
        combo.append("", "")
        active_id = ""
        shown = set()
        for filename, title, mimes in apps:
            if not _supports_mime(mimes, mime):
                continue
            combo.append(filename, title)
            shown.add(filename)
            if filename == current:
                active_id = filename
        # Keep the current default visible even if its desktop file does not
        # list this type, which is the case for the mailto handler here.
        if current and current not in shown:
            combo.append(current, by_id.get(current, current))
            active_id = current
        if active_id:
            combo.set_active_id(active_id)
        else:
            combo.set_active(0)

        def _set(widget: Gtk.ComboBoxText, mime=mime) -> None:
            filename = widget.get_active_id() or ""
            if filename:
                _run(["xdg-mime", "default", filename, mime], timeout=4)

        combo.connect("changed", _set)
        row.pack_start(cap, False, False, 0)
        row.pack_start(combo, True, True, 0)
        box.pack_start(row, False, False, 0)
    return box


def _gtk_theme():
    for path in (
        os.path.expanduser("~/.local/lib/hyprcore/gtk-apps/gtk-theme/python"),
        "/usr/local/lib/hyprcore/gtk-apps/gtk-theme/python",
        "/usr/share/hyprcore/gtk-theme/python",
    ):
        if os.path.isdir(path) and path not in sys.path:
            sys.path.insert(0, path)
    import gtk_theme

    return gtk_theme


def _rgb(hex_color: str) -> tuple[float, float, float]:
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) != 6:
        return (0.2, 0.2, 0.2)
    try:
        return tuple(int(raw[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return (0.2, 0.2, 0.2)


def _mix(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _rounded(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    if r < 0.5:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _pango_layout(cr: cairo.Context, text: str, px: float, bold: bool = False):
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription.from_string("DejaVu Sans, sans-serif")
    if bold:
        desc.set_weight(Pango.Weight.BOLD)
    desc.set_absolute_size(px * Pango.SCALE)
    layout.set_font_description(desc)
    layout.set_text(text, -1)
    return layout


def _pango_show(cr: cairo.Context, x: float, y: float, text: str, px: float, bold: bool = False) -> tuple[int, int]:
    layout = _pango_layout(cr, text, px, bold)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)
    return layout.get_pixel_size()


def _bar_colors(chrome, fill, fg, focused: bool) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    src = chrome.bar if focused else (chrome.bar_inactive or chrome.bar)
    if src:
        a = _rgb(src[0])
        b = _rgb(src[1]) if len(src) > 1 else _mix(a, fg, 0.22 if focused else 0.10)
        return a, b
    if focused:
        return _mix(fill, fg, 0.10), _mix(fill, fg, 0.22)
    return _mix(fill, fg, 0.06), _mix(fill, (0.0, 0.0, 0.0), 0.12)


def _paint_fake_window(cr, x, y, fw, fh, chrome, bg, fg, outer, inner, title: str, focused: bool) -> None:
    thickness = float(chrome.border_size)
    radius = float(chrome.rounding)
    highlight = _mix(outer, (1.0, 1.0, 1.0), 0.45)
    shadow = _mix(outer, (0.0, 0.0, 0.0), 0.45)
    fill = bg if focused else _mix(bg, (0.0, 0.0, 0.0), 0.08)

    _rounded(cr, x, y, fw, fh, radius)
    cr.set_source_rgb(*fill)
    cr.fill()

    if chrome.bevel == "inner":
        cr.set_source_rgb(*shadow)
        cr.set_line_width(max(2.0, thickness))
        _rounded(cr, x + thickness / 2, y + thickness / 2, max(1.0, fw - thickness), max(1.0, fh - thickness), radius)
        cr.stroke()
        cr.set_source_rgb(*highlight)
        cr.set_line_width(max(1.0, thickness * 0.35))
        inset = thickness * 0.55
        _rounded(
            cr,
            x + inset,
            y + inset,
            max(1.0, fw - inset * 2),
            max(1.0, fh - inset * 2),
            max(0.0, radius - inset * 0.3),
        )
        cr.stroke()
    elif chrome.bevel == "double":
        cr.set_source_rgb(*outer)
        cr.set_line_width(max(1.0, thickness * 0.4))
        _rounded(
            cr,
            x + thickness * 0.25,
            y + thickness * 0.25,
            max(1.0, fw - thickness * 0.5),
            max(1.0, fh - thickness * 0.5),
            radius,
        )
        cr.stroke()
        cr.set_source_rgb(*inner)
        inset = thickness * 0.75
        cr.set_line_width(max(1.0, thickness * 0.4))
        _rounded(
            cr,
            x + inset,
            y + inset,
            max(1.0, fw - inset * 2),
            max(1.0, fh - inset * 2),
            max(0.0, radius - inset * 0.4),
        )
        cr.stroke()
    else:
        rtl = chrome.gradient == "rtl"
        x0, x1 = (x + fw, x) if rtl else (x, x + fw)
        pat = cairo.LinearGradient(x0, y, x1, y)
        pat.add_color_stop_rgb(0.0, *outer)
        pat.add_color_stop_rgb(1.0, *inner)
        cr.set_source(pat)
        cr.set_line_width(max(1.0, thickness))
        _rounded(
            cr,
            x + thickness / 2,
            y + thickness / 2,
            max(1.0, fw - thickness),
            max(1.0, fh - thickness),
            max(0.0, radius),
        )
        cr.stroke()

    bar_h = 22.0
    bar_inset = max(2.0, thickness)
    inner_x = x + bar_inset
    inner_y = y + bar_inset
    inner_w = max(8.0, fw - bar_inset * 2)
    b0, b1 = _bar_colors(chrome, fill, fg, focused)
    if not focused:
        b0 = _mix(b0, (0.0, 0.0, 0.0), 0.12)
        b1 = _mix(b1, (0.0, 0.0, 0.0), 0.12)
    rtl = chrome.gradient == "rtl"
    gx0, gx1 = (inner_x + inner_w, inner_x) if rtl else (inner_x, inner_x + inner_w)
    bar = cairo.LinearGradient(gx0, inner_y, gx1, inner_y)
    bar.add_color_stop_rgb(0.0, *b0)
    bar.add_color_stop_rgb(1.0, *b1)
    cr.set_source(bar)
    cr.rectangle(inner_x, inner_y, inner_w, bar_h)
    cr.fill()

    cr.set_source_rgb(*fg)
    _pango_show(cr, inner_x + 8, inner_y + 4, title, 11, True)
    glyphs = (chrome.minimize, chrome.maximize, chrome.close)
    glyph_px = float(min(chrome.button_size, 22))
    gx = inner_x + inner_w - 8
    for glyph in reversed(glyphs):
        tw, _th = _pango_layout(cr, glyph, glyph_px, False).get_pixel_size()
        gx -= tw + 10
        _pango_show(cr, gx, inner_y + 2, glyph, glyph_px, False)


def _luminance(rgb: tuple[float, float, float]) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _paint_chip(cr, x, y, w, h, text, fill, ink, border=None) -> None:
    _rounded(cr, x, y, w, h, 8)
    cr.set_source_rgb(*fill)
    cr.fill()
    if border is not None:
        cr.set_source_rgb(*border)
        cr.set_line_width(1)
        _rounded(cr, x + 0.5, y + 0.5, max(1, w - 1), max(1, h - 1), 8)
        cr.stroke()
    tw, th = _pango_layout(cr, text, 13, True).get_pixel_size()
    cr.set_source_rgb(*ink)
    _pango_show(cr, x + (w - tw) / 2, y + (h - th) / 2, text, 13, True)


def _draw_theme_preview(area: Gtk.DrawingArea, cr: cairo.Context, profile) -> bool:
    w = area.get_allocated_width()
    h = area.get_allocated_height()
    if w < 20 or h < 20 or profile is None:
        return False
    cr.save()
    try:
        import hyprcore_choice_dialog as choice

        choice._rounded_rect(cr, 0, 0, w, h, 12)
        cr.clip()
    except Exception:
        pass
    bg = _rgb(profile.background)
    fg = _rgb(profile.foreground)
    palette = getattr(profile, "palette", ()) or ()
    accent = _rgb(palette[4]) if len(palette) > 4 else _mix(bg, fg, 0.45)
    selection = _mix(bg, fg, 0.16)
    hint = _mix(fg, bg, 0.38)
    border = _mix(bg, fg, 0.22)
    on_accent = (0.11, 0.12, 0.13) if _luminance(accent) >= 0.45 else fg
    cr.set_source_rgb(*bg)
    cr.paint()

    chrome_h = min(150.0, max(110.0, h * 0.42))
    cr.set_source_rgb(bg[0] * 0.55, bg[1] * 0.55, bg[2] * 0.55)
    cr.rectangle(0, 0, w, chrome_h)
    cr.fill()
    pad = 10.0
    stack = 16.0
    fw = max(48.0, w - pad * 2 - stack)
    fh = max(56.0, chrome_h - pad * 2 - stack)
    chrome = profile.chrome
    i0, i1 = profile.border_inactive_stops()
    a0, a1 = profile.border_active_stops()
    _paint_fake_window(
        cr, pad + stack, pad, fw, fh, chrome, bg, _mix(fg, bg, 0.45), _rgb(i0), _rgb(i1), "Inactive", False
    )
    _paint_fake_window(cr, pad, pad + stack, fw, fh, chrome, bg, fg, _rgb(a0), _rgb(a1), "Window", True)

    y = chrome_h + 12
    cr.set_source_rgb(*hint)
    _pango_show(cr, pad, y, "Settings", 11)
    y += 22
    row_w = max(40.0, w - pad * 2)
    row_h = 34.0
    _rounded(cr, pad, y, row_w, row_h, 6)
    cr.set_source_rgb(*selection)
    cr.fill()
    cr.set_source_rgb(*fg)
    _pango_show(cr, pad + 12, y + 8, "Selected item", 13, True)
    y += row_h + 4
    cr.set_source_rgb(*fg)
    _pango_show(cr, pad + 12, y + 8, "Item", 13)
    cr.set_source_rgb(*hint)
    _pango_show(cr, pad + 118, y + 10, "Detail", 11)
    y += row_h + 12
    gap = 8.0
    bw = max(40.0, (row_w - gap) / 2)
    bh = 34.0
    _paint_chip(cr, pad, y, bw, bh, "Button", _mix(bg, fg, 0.08), fg, border)
    _paint_chip(cr, pad + bw + gap, y, bw, bh, "Accent", accent, on_accent)
    cr.restore()
    return False


def themes_page() -> Gtk.Widget:
    box = _page()
    try:
        theme = _gtk_theme()
        profiles = theme.all_profiles()
    except Exception as exc:
        box.pack_start(_note(str(exc)), False, False, 0)
        return box
    if not profiles:
        box.pack_start(_note("No themes were found."), False, False, 0)
        return box

    names: dict[str, int] = {}
    for profile in profiles:
        names[profile.name] = names.get(profile.name, 0) + 1
    box.pack_start(_section("Theme"), False, False, 0)
    combo = Gtk.ComboBoxText()
    combo.set_hexpand(True)
    ids: list[str] = []
    for profile in profiles:
        ids.append(profile.id)
        label = profile.name if names[profile.name] == 1 else f"{profile.name} ({profile.id})"
        combo.append(profile.id, label)
    current = theme.load_theme_id()
    if current in ids:
        combo.set_active_id(current)
    else:
        combo.set_active(0)
    box.pack_start(combo, False, False, 0)

    active_i = max(0, combo.get_active())
    chosen = {"profile": profiles[active_i]}
    area = Gtk.DrawingArea()
    area.set_size_request(-1, 360)
    area.set_hexpand(True)
    frame = Gtk.ScrolledWindow()
    frame.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
    frame.get_style_context().add_class("hyprcore-well")
    frame.set_size_request(-1, 384)
    frame.add(area)
    box.pack_start(frame, False, False, 0)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    apply_btn = _button("Apply")
    edit_btn = _button("Edit")
    apply_btn.get_style_context().remove_class("hyprcore-secondary")
    apply_btn.get_style_context().add_class("hyprcore-primary")
    apply_btn.set_hexpand(True)
    edit_btn.set_hexpand(True)
    apply_btn.set_size_request(140, 40)
    edit_btn.set_size_request(140, 40)
    actions.pack_start(apply_btn, True, True, 0)
    actions.pack_start(edit_btn, True, True, 0)
    box.pack_start(actions, False, False, 0)
    status = _note(chosen["profile"].name)
    box.pack_start(status, False, False, 0)

    def _draw(widget, cr):
        return _draw_theme_preview(widget, cr, chosen["profile"])

    def _pick() -> object | None:
        index = int(combo.get_active())
        if index < 0 or index >= len(profiles):
            active_id = combo.get_active_id() or ""
            return next((item for item in profiles if item.id == active_id), None)
        return profiles[index]

    def _changed(*_a) -> None:
        profile = _pick()
        if profile is None:
            return
        chosen["profile"] = profile
        area.queue_draw()
        try:
            area.queue_draw_area(0, 0, area.get_allocated_width(), area.get_allocated_height())
        except Exception:
            pass
        if profile.id == theme.load_theme_id():
            status.set_text(f"{profile.name} is in use")
        else:
            status.set_text(profile.name)

    def _open_combo(*_a):
        # Exclusive hub grab eats dropdown selection; release while picking.
        try:
            import hyprcore_choice_dialog as choice

            choice.release_hub_keyboard_briefly()
        except Exception:
            pass
        return False

    def _apply(*_a) -> None:
        profile = chosen.get("profile") or _pick()
        if profile is None:
            return
        try:
            theme.select_theme(profile.id, gtk_version=3)
        except Exception as exc:
            status.set_text(str(exc))
            return
        # Restart the hub on Themes so glass/CSS pick up the new chrome.
        try:
            import hyprcore_choice_dialog as choice

            choice.request_hub_reopen("themes")
        except Exception:
            pass
        GLib.idle_add(Gtk.main_quit)

    def _edit(*_a) -> None:
        profile = chosen.get("profile") or _pick()
        if profile is None:
            return
        request = Path.home() / ".config" / "gtk-apps" / "editor-request"
        try:
            request.parent.mkdir(parents=True, exist_ok=True)
            request.write_text(profile.id + "\n", encoding="utf-8")
        except OSError as exc:
            status.set_text(str(exc))
            return
        exe = quick._which("gtk-theme-editor") or "gtk-theme-editor"
        quick._launch_detached([exe])
        GLib.idle_add(Gtk.main_quit)

    area.connect("draw", _draw)
    combo.connect("changed", _changed)
    combo.connect("button-press-event", _open_combo)
    try:
        combo.connect("notify::popup-shown", lambda *_: _open_combo())
    except TypeError:
        pass
    apply_btn.connect("clicked", _apply)
    edit_btn.connect("clicked", _edit)
    return box


def configs_page() -> Gtk.Widget:
    box = _page()
    root = Path.home() / "configs"
    box.pack_start(_note(str(root)), False, False, 0)
    if not root.is_dir():
        box.pack_start(_note("Configs folder was not found."), False, False, 0)
        return box
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.SINGLE)
    lst.get_style_context().add_class("hyprcore-list")
    files: list[Path] = []
    skip_dirs = {"secrets", ".git", "__pycache__"}
    skip_suf = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".odt", ".pdf"}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in skip_dirs for part in rel.parts):
            continue
        if path.suffix.lower() in skip_suf:
            continue
        try:
            if path.stat().st_size > 256_000:
                continue
        except OSError:
            continue
        files.append(path)
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("hyprcore-list-row")
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lab = Gtk.Label(label=rel.name, xalign=0.0)
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        lab.get_style_context().add_class("hyprcore-row-title")
        folder = str(rel.parent) if str(rel.parent) != "." else "configs"
        desc = Gtk.Label(label=folder, xalign=0.0)
        desc.set_ellipsize(Pango.EllipsizeMode.END)
        desc.get_style_context().add_class("hyprcore-row-desc")
        text.pack_start(lab, False, False, 0)
        text.pack_start(desc, False, False, 0)
        row.add(text)
        row._path = path  # type: ignore[attr-defined]
        lst.add(row)
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-list-frame")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_size_request(-1, 240)
    scroll.set_vexpand(True)
    scroll.add(lst)
    box.pack_start(scroll, True, True, 0)
    buf = Gtk.TextBuffer()
    view = Gtk.TextView.new_with_buffer(buf)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.get_style_context().add_class("hyprcore-text")
    text_scroll = Gtk.ScrolledWindow()
    text_scroll.get_style_context().add_class("hyprcore-well")
    text_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    text_scroll.set_vexpand(True)
    text_scroll.set_size_request(-1, 240)
    text_scroll.add(view)
    _clear_log(text_scroll, view)
    box.pack_start(text_scroll, True, True, 0)
    current: dict = {"path": None}
    buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    save = _button("Save")
    edit = _button("Open in editor")
    buttons.pack_start(save, False, False, 0)
    buttons.pack_start(edit, False, False, 0)
    box.pack_start(buttons, False, False, 0)
    msg = _note("")
    box.pack_start(msg, False, False, 0)

    def _show(_lb, row) -> None:
        path = getattr(row, "_path", None)
        if path is None:
            return
        current["path"] = path
        try:
            buf.set_text(path.read_text(encoding="utf-8", errors="replace"))
            msg.set_text(str(path.relative_to(root)))
        except OSError as exc:
            msg.set_text(str(exc))

    def _save(*_a) -> None:
        path = current.get("path")
        if path is None:
            return
        try:
            path.write_text(buf.get_text(*buf.get_bounds(), True), encoding="utf-8")
            msg.set_text("Saved")
        except OSError as exc:
            msg.set_text(str(exc))

    def _open(*_a) -> None:
        path = current.get("path")
        if path is None:
            return
        exe = quick._which("gtk-edit") or "gtk-edit"
        quick._launch_detached([exe, str(path)])

    lst.connect("row-activated", _show)
    save.connect("clicked", _save)
    edit.connect("clicked", _open)
    return box


def screensaver_page() -> Gtk.Widget:
    box = _page()
    idle = 300
    mode = "clock"
    if _SCREEN_INI.is_file():
        cfg = configparser.ConfigParser()
        try:
            cfg.read(_SCREEN_INI)
            idle = cfg.getint("idle", "seconds", fallback=idle)
            mode = cfg.get("screensaver", "mode", fallback=mode)
        except (configparser.Error, OSError, ValueError):
            pass
    box.pack_start(_section("Idle"), False, False, 0)
    idle_combo = Gtk.ComboBoxText()
    idle_values = [sec for sec, _label in _SCREEN_IDLE]
    for sec, label in _SCREEN_IDLE:
        idle_combo.append_text(label)
    if idle in idle_values:
        idle_combo.set_active(idle_values.index(idle))
    else:
        idle_combo.append_text(f"{idle} seconds")
        idle_combo.set_active(len(idle_values))
        idle_values.append(idle)
    box.pack_start(idle_combo, False, False, 0)
    box.pack_start(_section("Style"), False, False, 0)
    mode_combo = Gtk.ComboBoxText()
    mode_ids = [mid for mid, _label in _SCREEN_MODES]
    for _mid, label in _SCREEN_MODES:
        mode_combo.append_text(label)
    mode_combo.set_active(mode_ids.index(mode) if mode in mode_ids else 0)
    box.pack_start(mode_combo, False, False, 0)
    msg = _note("")
    save = _button("Save")

    def _save(*_a) -> None:
        sec = idle_values[idle_combo.get_active()] if idle_combo.get_active() >= 0 else 300
        mid = mode_ids[mode_combo.get_active()] if mode_combo.get_active() >= 0 else "clock"
        _SCREEN_DIR.mkdir(parents=True, exist_ok=True)
        cfg = configparser.ConfigParser()
        if _SCREEN_INI.is_file():
            cfg.read(_SCREEN_INI)
        if not cfg.has_section("idle"):
            cfg.add_section("idle")
        if not cfg.has_section("screensaver"):
            cfg.add_section("screensaver")
        cfg.set("idle", "seconds", str(sec))
        cfg.set("screensaver", "mode", mid)
        try:
            with _SCREEN_INI.open("w", encoding="utf-8") as fh:
                cfg.write(fh)
            msg.set_text("Saved")
        except OSError as exc:
            msg.set_text(str(exc))

    enabled = _button("Enable idle screensaver")

    def _enable(*_a) -> None:
        ok, out = _run(["systemctl", "--user", "enable", "--now", _SCREEN_UNIT], timeout=15)
        msg.set_text("Enabled" if ok else (out or "Could not enable the idle service"))

    save.connect("clicked", _save)
    enabled.connect("clicked", _enable)
    box.pack_start(save, False, False, 0)
    box.pack_start(enabled, False, False, 0)
    box.pack_start(msg, False, False, 0)
    return box


_WAYBAR_DIR = Path.home() / ".config" / "waybar"
_WAYBAR_MODULES = _WAYBAR_DIR / "modules.toml"
_WAYBAR_MODULE_DEFAULTS: dict[str, bool] = {
    "show_clock": True,
    "show_weather": True,
    "show_gtk_sync": True,
    "show_volume": True,
    "show_cpu": True,
    "show_memory": True,
    "show_network": True,
    "show_battery": True,
    "show_power": True,
    "volume_show_value": False,
    "cpu_show_value": False,
    "memory_show_value": False,
    "network_show_value": True,
    "battery_show_value": True,
}
_WAYBAR_MODULE_ROWS: tuple[tuple[str, str, str | None, str | None], ...] = (
    ("show_clock", "Date & Time", None, None),
    ("show_weather", "Weather", None, None),
    ("show_gtk_sync", "GTK Sync", None, None),
    ("show_volume", "Volume", "volume_show_value", "Show value"),
    ("show_cpu", "CPU", "cpu_show_value", "Show %"),
    ("show_memory", "Memory (RAM)", "memory_show_value", "Show %"),
    ("show_network", "Network", "network_show_value", "Show ↑/↓"),
    ("show_battery", "Battery", "battery_show_value", "Show %"),
    ("show_power", "Session & power", None, None),
)


def _waybar_load_modules() -> dict[str, bool]:
    prefs = dict(_WAYBAR_MODULE_DEFAULTS)
    # Prefer ~/.config/waybar (symlink), then ~/configs/waybar.
    for path in (
        _WAYBAR_MODULES,
        Path.home() / "configs" / "waybar" / "modules.toml",
    ):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            s = line.split("#", 1)[0].strip()
            if "=" not in s:
                continue
            k, _, v = s.partition("=")
            key = k.strip()
            if key in prefs:
                prefs[key] = v.strip().lower() in ("1", "true", "yes", "on")
        break
    return prefs


def _waybar_write_modules(prefs: dict[str, bool]) -> Path:
    lines = [
        "# Waybar right-module visibility (Settings → Waybar).",
        "# show_* = include the module; *_show_value = show numeric / rate text beside it.",
        "",
    ]
    for key in (
        "show_clock",
        "show_weather",
        "show_gtk_sync",
        "show_volume",
        "show_cpu",
        "show_memory",
        "show_network",
        "show_battery",
        "show_power",
    ):
        lines.append(f"{key} = {'true' if prefs.get(key, True) else 'false'}")
    lines.append("")
    for key in (
        "volume_show_value",
        "cpu_show_value",
        "memory_show_value",
        "network_show_value",
        "battery_show_value",
    ):
        default = _WAYBAR_MODULE_DEFAULTS.get(key, False)
        lines.append(f"{key} = {'true' if prefs.get(key, default) else 'false'}")
    lines.append("")
    text = "\n".join(lines)
    written: list[Path] = []
    for path in (
        _WAYBAR_MODULES,
        Path.home() / "configs" / "waybar" / "modules.toml",
    ):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Same inode when ~/.config/waybar → ~/configs/waybar.
            real = path.resolve()
            if any(w.resolve() == real for w in written):
                continue
            path.write_text(text, encoding="utf-8")
            written.append(path)
        except OSError:
            continue
    if not written:
        raise OSError("Could not write waybar/modules.toml")
    return written[0]


def _waybar_restart() -> tuple[bool, str]:
    apply = _WAYBAR_DIR / "scripts" / "apply-modules.py"
    conf = _WAYBAR_DIR / "config"
    launch = _WAYBAR_DIR / "scripts" / "launch.sh"
    if not apply.is_file():
        apply = Path.home() / "configs" / "waybar" / "scripts" / "apply-modules.py"
        conf = Path.home() / "configs" / "waybar" / "config"
        launch = Path.home() / "configs" / "waybar" / "scripts" / "launch.sh"
    if apply.is_file():
        ok, out = _run(["python3", str(apply), str(conf)], timeout=8)
        if not ok:
            return False, out or "apply-modules failed"
    _run(["killall", "waybar"], timeout=4)
    if not launch.is_file():
        return False, "waybar launch.sh not found"
    try:
        subprocess.Popen(
            ["bash", str(launch)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return False, str(exc)
    return True, "Waybar reloaded"


def waybar_page() -> Gtk.Widget:
    """Toggle which modules appear on the Waybar, then Save to apply."""
    box = _page()
    box.pack_start(
        _note(
            "Choose what appears on the right side of the Waybar. "
            "Press Save to write the prefs and reload the bar."
        ),
        False,
        False,
        0,
    )
    state = _waybar_load_modules()
    draft = dict(state)

    box.pack_start(_section("Modules"), False, False, 0)
    has_weather_key = bool(_weather_read().get("api_key"))
    for show_key, label, value_key, value_label in _WAYBAR_MODULE_ROWS:
        if show_key == "show_weather" and not has_weather_key:
            continue
        box.pack_start(
            _switch_row(
                label,
                draft.get(show_key, True),
                lambda on, k=show_key: draft.__setitem__(k, on),
            ),
            False,
            False,
            0,
        )
        if value_key and value_label:
            indent = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            pad = Gtk.Label(label="    ")
            indent.pack_start(pad, False, False, 0)
            sub = _switch_row(
                value_label,
                draft.get(value_key, False),
                lambda on, k=value_key: draft.__setitem__(k, on),
            )
            indent.pack_start(sub, True, True, 0)
            box.pack_start(indent, False, False, 0)

    msg = _note("")
    save = _button("Save")
    try:
        import hyprcore_choice_dialog as choice

        save.get_style_context().remove_class("hyprcore-secondary")
        save.get_style_context().add_class("hyprcore-primary")
        choice.paint_settings_button(save)
    except Exception:
        pass

    def _save(*_a) -> None:
        try:
            _waybar_write_modules(draft)
        except OSError as exc:
            msg.set_text(str(exc))
            return
        ok, out = _waybar_restart()
        msg.set_text("Saved — Waybar reloaded." if ok else (out or "Saved, but Waybar did not restart."))

    save.connect("clicked", _save)
    box.pack_start(save, False, False, 0)
    box.pack_start(msg, False, False, 0)
    return box


# --- xfce4-power-manager (xfconf) helpers ---------------------------------

_XFPM_CHANNEL = "xfce4-power-manager"
_XFPM_PREFIX = "/xfce4-power-manager/"

# XfpmShutdownRequest (common/xfpm-enum-glib.h) — order matters.
_XFPM_SHUTDOWN = (
    (0, "Do nothing"),
    (1, "Suspend"),
    (2, "Hibernate"),
    (3, "Ask"),
    (4, "Shut down"),
    (5, "Hybrid sleep"),
)

# XfpmLidTriggerAction — order matters.
_XFPM_LID = (
    (0, "Blank display"),
    (1, "Suspend"),
    (2, "Hibernate"),
    (3, "Lock screen"),
    (4, "Do nothing"),
    (5, "Hybrid sleep"),
    (6, "Shut down"),
)

# Common inactivity / DPMS minute choices (0 = Never).
_XFPM_MINUTES = (
    (0, "Never"),
    (1, "1 minute"),
    (2, "2 minutes"),
    (3, "3 minutes"),
    (5, "5 minutes"),
    (10, "10 minutes"),
    (15, "15 minutes"),
    (20, "20 minutes"),
    (30, "30 minutes"),
    (45, "45 minutes"),
    (60, "1 hour"),
)


def _xfpm_get(name: str, default: str = "") -> str:
    path = name if name.startswith("/") else f"{_XFPM_PREFIX}{name}"
    ok, out = _run(["xfconf-query", "-c", _XFPM_CHANNEL, "-p", path], timeout=3)
    if not ok:
        return default
    return (out or "").strip()


def _xfpm_get_int(name: str, default: int = 0) -> int:
    raw = _xfpm_get(name, "")
    if not raw:
        return default
    try:
        return int(float(raw.split()[0]))
    except (TypeError, ValueError, IndexError):
        return default


def _xfpm_get_bool(name: str, default: bool = False) -> bool:
    raw = _xfpm_get(name, "").lower()
    if raw in ("true", "1", "yes", "on"):
        return True
    if raw in ("false", "0", "no", "off"):
        return False
    return default


def _xfpm_set(name: str, typ: str, value) -> None:
    path = name if name.startswith("/") else f"{_XFPM_PREFIX}{name}"
    argv = [
        "xfconf-query",
        "-c",
        _XFPM_CHANNEL,
        "-p",
        path,
        "-n",
        "-t",
        typ,
        "-s",
        str(value),
    ]
    ok, _out = _run(argv, timeout=3)
    if ok:
        return
    _run(
        ["xfconf-query", "-c", _XFPM_CHANNEL, "-p", path, "-t", typ, "-s", str(value)],
        timeout=3,
    )


def _ensure_power_manager() -> None:
    for name in ("hyprcore-ensure-power-manager", "neuronix-ensure-power-manager"):
        path = name
        for candidate in (
            Path.home() / ".local/bin" / name,
            Path("/usr/local/bin") / name,
            Path("/usr/bin") / name,
        ):
            if candidate.is_file():
                path = str(candidate)
                break
        ok, _ = _run([path], timeout=8)
        if ok or Path(path).is_file():
            return


def _can_suspend() -> bool:
    ok, out = _run(
        [
            "busctl",
            "--system",
            "get-property",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "CanSuspend",
        ],
        timeout=3,
    )
    if ok and "yes" in out.lower():
        return True
    try:
        return "mem" in Path("/sys/power/state").read_text(encoding="utf-8").split()
    except OSError:
        return True


def _can_hibernate() -> bool:
    ok, out = _run(
        [
            "busctl",
            "--system",
            "get-property",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "CanHibernate",
        ],
        timeout=3,
    )
    if ok and "yes" in out.lower():
        return True
    try:
        return "disk" in Path("/sys/power/state").read_text(encoding="utf-8").split()
    except OSError:
        return False


def _has_lid() -> bool:
    lid = Path("/proc/acpi/button/lid")
    return lid.is_dir() and any(lid.iterdir())


def _brightness_pct() -> int:
    ok, out = _run(["brightnessctl", "-m", "info"], timeout=3)
    if ok and out:
        # device,class,current,percent%,max
        parts = out.split(",")
        if len(parts) >= 4:
            try:
                return int(parts[3].rstrip("%"))
            except ValueError:
                pass
    ok, out = _run(["brightnessctl", "get"], timeout=3)
    ok2, mx = _run(["brightnessctl", "max"], timeout=3)
    try:
        cur = int((out or "0").split()[0])
        top = int((mx or "1").split()[0]) or 1
        return max(0, min(100, int(round(100.0 * cur / top))))
    except (TypeError, ValueError, IndexError):
        return 0


def _set_brightness_pct(pct: int) -> None:
    pct = max(0, min(100, int(pct)))
    _run(["brightnessctl", "set", f"{pct}%"], timeout=3)


def _combo_row(label: str, choices: list[tuple[int, str]], current: int, on_pick) -> Gtk.Box:
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    row.get_style_context().add_class("hyprcore-pref-row")
    cap = Gtk.Label(label=label, xalign=0.0)
    cap.set_hexpand(True)
    combo = Gtk.ComboBoxText()
    values = [val for val, _lab in choices]
    for _val, lab in choices:
        combo.append_text(lab)
    if current in values:
        combo.set_active(values.index(current))
    else:
        combo.append_text(str(current))
        values.append(current)
        combo.set_active(len(values) - 1)
    armed = {"ok": False}

    def _changed(widget: Gtk.ComboBoxText) -> None:
        if not armed["ok"]:
            return
        idx = widget.get_active()
        if idx < 0 or idx >= len(values):
            return
        on_pick(values[idx])

    combo.connect("changed", _changed)

    def _arm() -> bool:
        armed["ok"] = True
        return False

    GLib.idle_add(_arm)
    row.pack_start(cap, True, True, 0)
    row.pack_end(combo, False, False, 0)
    return row


def _filter_shutdown_choices(include_ask: bool = True) -> list[tuple[int, str]]:
    can_s = _can_suspend()
    can_h = _can_hibernate()
    out: list[tuple[int, str]] = []
    for val, lab in _XFPM_SHUTDOWN:
        if val == 1 and not can_s:
            continue
        if val == 2 and not can_h:
            continue
        if val == 5 and not (can_s and can_h):
            continue
        if val == 3 and not include_ask:
            continue
        out.append((val, lab))
    return out or [(0, "Do nothing")]


def _filter_lid_choices() -> list[tuple[int, str]]:
    can_s = _can_suspend()
    can_h = _can_hibernate()
    out: list[tuple[int, str]] = []
    for val, lab in _XFPM_LID:
        if val == 1 and not can_s:
            continue
        if val == 2 and not can_h:
            continue
        if val == 5 and not (can_s and can_h):
            continue
        out.append((val, lab))
    return out or [(4, "Do nothing")]


def _session_action(action: str) -> None:
    helper = "hyprcore-session-action"
    for candidate in (
        Path.home() / ".local/bin" / "hyprcore-session-action",
        Path("/usr/local/bin") / "hyprcore-session-action",
        Path.home() / ".local/bin" / "neuronix-session-action",
        Path("/usr/local/bin") / "neuronix-session-action",
    ):
        if candidate.is_file():
            helper = str(candidate)
            break
    try:
        quick._launch_detached([helper, action])
    except Exception:
        _run([helper, action], timeout=4)
    GLib.idle_add(Gtk.main_quit)


def power_page() -> Gtk.Widget:
    """Battery, brightness, xfce4-power-manager prefs, and session actions."""
    box = _page()
    GLib.idle_add(lambda: (_ensure_power_manager(), False)[1])

    # --- Battery ------------------------------------------------------------
    box.pack_start(_section("Battery"), False, False, 0)
    bat_status = _note("")
    bat_detail = _note("")
    box.pack_start(bat_status, False, False, 0)
    box.pack_start(bat_detail, False, False, 0)
    profile_note = _note("")
    box.pack_start(profile_note, False, False, 0)
    profile_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    profile_btns: dict[str, Gtk.Button] = {}
    for name in ("power-saver", "balanced", "performance"):
        btn = _button(name)
        profile_btns[name] = btn

        def _set_profile(_b, n=name) -> None:
            _run(["powerprofilesctl", "set", n], timeout=4)
            _refresh_battery()

        btn.connect("clicked", _set_profile)
        profile_row.pack_start(btn, False, False, 0)
    box.pack_start(profile_row, False, False, 0)

    def _refresh_battery() -> None:
        supply = Path("/sys/class/power_supply")
        bats = sorted(p for p in supply.glob("BAT*") if p.is_dir()) if supply.is_dir() else []
        if not bats:
            bat_status.set_text("No battery. This machine is on external power.")
            bat_detail.set_text("")
            profile_note.set_text("")
            profile_row.set_sensitive(False)
            return
        profile_row.set_sensitive(True)
        bat = bats[0]

        def _read(name: str) -> str:
            try:
                return (bat / name).read_text(encoding="utf-8").strip()
            except OSError:
                return ""

        cap = _read("capacity") or "—"
        state = _read("status") or "—"
        bat_status.set_text(f"{bat.name}  ·  {cap}%  ·  {state}")
        now = _read("energy_now") or _read("charge_now")
        full = _read("energy_full") or _read("charge_full")
        bat_detail.set_text(f"Charge {now} / {full}" if now and full else "")
        ok, profile = _run(["powerprofilesctl", "get"], timeout=3)
        if ok and profile:
            profile_note.set_text(f"Power profile: {profile}")
            for name, btn in profile_btns.items():
                ctx = btn.get_style_context()
                if name == profile:
                    ctx.add_class("hyprcore-primary")
                    ctx.remove_class("hyprcore-secondary")
                else:
                    ctx.add_class("hyprcore-secondary")
                    ctx.remove_class("hyprcore-primary")
        else:
            profile_note.set_text("")
            profile_row.hide()

    _refresh_battery()

    def _poll_battery() -> bool:
        if not box.get_mapped():
            return False
        _refresh_battery()
        return True

    GLib.timeout_add_seconds(15, _poll_battery)

    # --- Brightness ---------------------------------------------------------
    box.pack_start(_section("Brightness"), False, False, 0)
    bright_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    bright_row.get_style_context().add_class("hyprcore-pref-row")
    bright_lbl = Gtk.Label(label=f"{_brightness_pct()}%", xalign=1.0)
    bright_lbl.set_width_chars(4)
    bright_lbl.get_style_context().add_class("hyprcore-subtitle")
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_draw_value(False)
    scale.set_hexpand(True)
    scale.get_style_context().add_class("hyprcore-scale")
    scale.set_value(_brightness_pct())
    armed_bright = {"ok": False}

    def _on_bright(s: Gtk.Scale) -> None:
        if not armed_bright["ok"]:
            return
        pct = int(round(s.get_value()))
        bright_lbl.set_text(f"{pct}%")
        _set_brightness_pct(pct)

    scale.connect("value-changed", _on_bright)
    GLib.idle_add(lambda: (armed_bright.update(ok=True), False)[1])
    bright_row.pack_start(scale, True, True, 0)
    bright_row.pack_start(bright_lbl, False, False, 0)
    box.pack_start(bright_row, False, False, 0)

    # --- Buttons & lid ------------------------------------------------------
    box.pack_start(_section("Buttons & lid"), False, False, 0)
    shutdown_choices = _filter_shutdown_choices(include_ask=True)
    lid_choices = _filter_lid_choices()
    box.pack_start(
        _combo_row(
            "When the power button is pressed",
            shutdown_choices,
            _xfpm_get_int("power-button-action", 3),
            lambda v: _xfpm_set("power-button-action", "uint", v),
        ),
        False,
        False,
        0,
    )
    if _has_lid():
        box.pack_start(
            _combo_row(
                "When the lid is closed on battery",
                lid_choices,
                _xfpm_get_int("lid-action-on-battery", 1),
                lambda v: _xfpm_set("lid-action-on-battery", "uint", v),
            ),
            False,
            False,
            0,
        )
        box.pack_start(
            _combo_row(
                "When the lid is closed on AC",
                lid_choices,
                _xfpm_get_int("lid-action-on-ac", 4),
                lambda v: _xfpm_set("lid-action-on-ac", "uint", v),
            ),
            False,
            False,
            0,
        )
    box.pack_start(
        _switch_row(
            "Status notifications",
            _xfpm_get_bool("general-notification", True),
            lambda on: _xfpm_set("general-notification", "bool", "true" if on else "false"),
        ),
        False,
        False,
        0,
    )
    box.pack_start(
        _switch_row(
            "System tray icon",
            _xfpm_get_bool("show-tray-icon", False),
            lambda on: _xfpm_set("show-tray-icon", "bool", "true" if on else "false"),
        ),
        False,
        False,
        0,
    )

    # --- System power saving ------------------------------------------------
    box.pack_start(_section("System power saving"), False, False, 0)
    sleep_mode_choices = [
        c for c in _filter_shutdown_choices(include_ask=False) if c[0] in (1, 2, 5)
    ] or [(1, "Suspend")]
    box.pack_start(
        _combo_row(
            "On battery — sleep when inactive for",
            list(_XFPM_MINUTES),
            _xfpm_get_int("inactivity-on-battery", 0),
            lambda v: _xfpm_set("inactivity-on-battery", "uint", v),
        ),
        False,
        False,
        0,
    )
    box.pack_start(
        _combo_row(
            "On battery — system sleep mode",
            sleep_mode_choices,
            _xfpm_get_int("inactivity-sleep-mode-on-battery", 1),
            lambda v: _xfpm_set("inactivity-sleep-mode-on-battery", "uint", v),
        ),
        False,
        False,
        0,
    )
    box.pack_start(
        _combo_row(
            "On AC — sleep when inactive for",
            list(_XFPM_MINUTES),
            _xfpm_get_int("inactivity-on-ac", 0),
            lambda v: _xfpm_set("inactivity-on-ac", "uint", v),
        ),
        False,
        False,
        0,
    )
    box.pack_start(
        _combo_row(
            "On AC — system sleep mode",
            sleep_mode_choices,
            _xfpm_get_int("inactivity-sleep-mode-on-ac", 1),
            lambda v: _xfpm_set("inactivity-sleep-mode-on-ac", "uint", v),
        ),
        False,
        False,
        0,
    )

    crit = max(1, min(70, _xfpm_get_int("critical-power-level", 10)))
    crit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    crit_row.get_style_context().add_class("hyprcore-pref-row")
    crit_cap = Gtk.Label(label="Critical battery power level", xalign=0.0)
    crit_cap.set_hexpand(True)
    crit_spin = Gtk.SpinButton.new_with_range(1, 70, 1)
    crit_spin.set_value(crit)
    armed_crit = {"ok": False}

    def _on_crit(spin: Gtk.SpinButton) -> None:
        if not armed_crit["ok"]:
            return
        _xfpm_set("critical-power-level", "uint", int(spin.get_value()))

    crit_spin.connect("value-changed", _on_crit)
    GLib.idle_add(lambda: (armed_crit.update(ok=True), False)[1])
    crit_row.pack_start(crit_cap, True, True, 0)
    crit_row.pack_end(crit_spin, False, False, 0)
    box.pack_start(crit_row, False, False, 0)
    box.pack_start(
        _combo_row(
            "On critical battery power",
            _filter_shutdown_choices(include_ask=True),
            _xfpm_get_int("critical-power-action", 0),
            lambda v: _xfpm_set("critical-power-action", "uint", v),
        ),
        False,
        False,
        0,
    )
    box.pack_start(
        _switch_row(
            "Lock screen when system is going to sleep",
            _xfpm_get_bool("lock-screen-suspend-hibernate", True),
            lambda on: _xfpm_set(
                "lock-screen-suspend-hibernate", "bool", "true" if on else "false"
            ),
        ),
        False,
        False,
        0,
    )

    # --- Display ------------------------------------------------------------
    box.pack_start(_section("Display"), False, False, 0)
    box.pack_start(
        _switch_row(
            "Handle display power management (DPMS)",
            _xfpm_get_bool("dpms-enabled", True),
            lambda on: _xfpm_set("dpms-enabled", "bool", "true" if on else "false"),
        ),
        False,
        False,
        0,
    )
    for label, key, typ in (
        ("On battery — blank after", "blank-on-battery", "int"),
        ("On battery — put display to sleep after", "dpms-on-battery-sleep", "uint"),
        ("On battery — switch display off after", "dpms-on-battery-off", "uint"),
        ("On AC — blank after", "blank-on-ac", "int"),
        ("On AC — put display to sleep after", "dpms-on-ac-sleep", "uint"),
        ("On AC — switch display off after", "dpms-on-ac-off", "uint"),
        ("On battery — reduce brightness after", "brightness-inactivity-on-battery", "uint"),
        ("On AC — reduce brightness after", "brightness-inactivity-on-ac", "uint"),
    ):
        box.pack_start(
            _combo_row(
                label,
                list(_XFPM_MINUTES),
                _xfpm_get_int(key, 0),
                lambda v, k=key, t=typ: _xfpm_set(k, t, v),
            ),
            False,
            False,
            0,
        )

    for label, key in (
        ("On battery — reduce brightness to", "brightness-level-on-battery"),
        ("On AC — reduce brightness to", "brightness-level-on-ac"),
    ):
        level = max(1, min(100, _xfpm_get_int(key, 100)))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("hyprcore-pref-row")
        cap = Gtk.Label(label=label, xalign=0.0)
        cap.set_hexpand(True)
        pct = Gtk.Label(label=f"{level}%", xalign=1.0)
        pct.set_width_chars(4)
        pct.get_style_context().add_class("hyprcore-subtitle")
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        sc.set_draw_value(False)
        sc.set_hexpand(True)
        sc.get_style_context().add_class("hyprcore-scale")
        sc.set_value(level)
        armed = {"ok": False}

        def _on_level(s: Gtk.Scale, k=key, lab=pct, gate=armed) -> None:
            if not gate["ok"]:
                return
            val = int(round(s.get_value()))
            lab.set_text(f"{val}%")
            _xfpm_set(k, "uint", val)

        sc.connect("value-changed", _on_level)
        GLib.idle_add(lambda gate=armed: (gate.update(ok=True), False)[1])
        # Label starts on the left; the slider and percent sit on the right.
        cap.set_hexpand(True)
        sc.set_hexpand(False)
        sc.set_size_request(220, -1)
        row.pack_start(cap, True, True, 0)
        row.pack_start(sc, False, False, 0)
        row.pack_start(pct, False, False, 0)
        box.pack_start(row, False, False, 0)

    return box


def session_page() -> Gtk.Widget:
    """Log out, reboot, and shut down."""
    box = _page()
    box.pack_start(_note("End this session or power off the computer."), False, False, 0)
    for action, label, desc, icon_name in (
        ("logout", "Log out", "End this session", "system-log-out"),
        ("reboot", "Reboot", "Restart this computer", "system-reboot"),
        ("shutdown", "Shut down", "Power off this computer", "system-shutdown"),
    ):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_margin_top(6)
        row.set_margin_bottom(6)
        row.get_style_context().add_class("hyprcore-pref-row")
        icon = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)
        icon.set_valign(Gtk.Align.CENTER)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        text.set_valign(Gtk.Align.CENTER)
        title = Gtk.Label(label=label, xalign=0.0)
        title.get_style_context().add_class("hyprcore-row-title")
        hint = Gtk.Label(label=desc, xalign=0.0)
        hint.get_style_context().add_class("hyprcore-subtitle")
        text.pack_start(title, False, False, 0)
        text.pack_start(hint, False, False, 0)
        btn = _button(label)
        btn.set_valign(Gtk.Align.CENTER)
        btn.set_halign(Gtk.Align.END)
        btn.set_size_request(128, 36)
        btn.connect("clicked", lambda *_a, a=action: _session_action(a))
        row.pack_start(icon, False, False, 0)
        row.pack_start(text, True, True, 0)
        row.pack_start(btn, False, False, 0)
        box.pack_start(row, False, False, 0)
    return box


def system_page() -> Gtk.Widget:
    box = _page()
    os_name = platform.system()
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip().strip('"')
                break
    except OSError:
        pass
    uptime = "—"
    try:
        secs = int(float(Path("/proc/uptime").read_text().split()[0]))
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        parts = []
        if days:
            parts.append(f"{days}d")
        if hours:
            parts.append(f"{hours}h")
        parts.append(f"{rem // 60}m")
        uptime = " ".join(parts)
    except OSError:
        pass
    cpu = platform.processor() or "—"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    ram = "—"
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, _, val = line.partition(":")
            mem[key.strip()] = int(val.split()[0])
        ram = f"{(mem['MemTotal'] - mem['MemAvailable']) // 1024} / {mem['MemTotal'] // 1024} MB"
    except (OSError, KeyError, ValueError):
        pass
    gpu = "—"
    ok, lspci = _run(["lspci"], timeout=4)
    if ok:
        for line in lspci.splitlines():
            if any(token in line for token in ("VGA compatible", "3D controller", "Display controller")):
                gpu = line.split(":", 2)[-1].strip()
                break
    for label, value in (
        ("Hostname", platform.node() or "—"),
        ("OS", os_name),
        ("Kernel", platform.release()),
        ("Uptime", uptime),
        ("CPU", cpu),
        ("Cores", str(os.cpu_count() or "—")),
        ("Memory", ram),
        ("GPU", gpu),
    ):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        name = Gtk.Label(label=label, xalign=0.0)
        name.set_width_chars(12)
        name.get_style_context().add_class("hyprcore-row-title")
        val = _note(value)
        row.pack_start(name, False, False, 0)
        row.pack_start(val, True, True, 0)
        box.pack_start(row, False, False, 0)

    box.pack_start(_section("CPU"), False, False, 0)
    quick.pack_cpu_controls(
        box, quit_on_advanced=False, compact=True, include_btop=False, framed=False
    )
    box.pack_start(_section("Memory"), False, False, 0)
    quick.pack_memory_controls(
        box, quit_on_advanced=False, compact=True, include_btop=False, framed=False
    )
    btop = _button("Open btop…")
    btop.connect("clicked", lambda *_a: quick._open_btop_detached(quit_after=True))
    box.pack_start(btop, False, False, 0)
    return box


def _keyboard_options() -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.pack_start(_note("Layout is applied live and saved in the Hyprland input block."), False, False, 0)

    def _opt(key: str) -> str:
        ok, out = _run(["hyprctl", "getoption", f"input:{key}"], timeout=3)
        if not ok:
            return ""
        for line in out.splitlines():
            if "str:" in line:
                return line.split("str:", 1)[1].strip().strip('"')
        return ""

    fields = {}
    for key, label in (
        ("kb_layout", "Layout"),
        ("kb_variant", "Variant"),
        ("kb_options", "Options"),
        ("kb_model", "Model"),
    ):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("hyprcore-pref-row")
        cap = Gtk.Label(label=label, xalign=0.0)
        cap.set_width_chars(12)
        cap.get_style_context().add_class("hyprcore-row-title")
        ent = Gtk.Entry()
        ent.set_hexpand(True)
        ent.set_text(_opt(key))
        row.pack_start(cap, False, False, 0)
        row.pack_start(ent, True, True, 0)
        box.pack_start(row, False, False, 0)
        fields[key] = ent
    msg = _note("")
    apply = _button("Apply")

    def _apply(*_a) -> None:
        values = {key: ent.get_text().strip() for key, ent in fields.items()}
        if not values["kb_layout"]:
            values["kb_layout"] = "us"
        errors = []
        for key, val in values.items():
            ok, out = _run(["hyprctl", "keyword", f"input:{key}", val], timeout=3)
            if not ok:
                errors.append(out or key)
        conf = Path.home() / ".config" / "hypr" / "hyprland.lua"
        if not conf.is_file():
            conf = Path.home() / "configs" / "hypr" / "hyprland.lua"
        if not conf.is_file():
            conf = Path.home() / ".config" / "hypr" / "hyprland.conf"
        if not conf.is_file():
            conf = Path.home() / "configs" / "hypr" / "hyprland.conf"
        if conf.is_file():
            try:
                text = conf.read_text(encoding="utf-8")
                import re

                for key, val in values.items():
                    write_val = f'"{val}"' if conf.suffix == ".lua" else val
                    pat = re.compile(rf"(?m)^(\s*){re.escape(key)}\s*=(.*)$")
                    m = pat.search(text)
                    if m:
                        # Keep trailing commas so Lua tables stay valid.
                        tail = m.group(2).split("--", 1)[0].rstrip()
                        comma = "," if tail.endswith(",") else ""
                        text = pat.sub(rf"\1{key} = {write_val}{comma}", text, count=1)
                conf.write_text(text, encoding="utf-8")
            except OSError as exc:
                errors.append(str(exc))
        msg.set_text("Applied" if not errors else "; ".join(errors))

    apply.connect("clicked", _apply)
    box.pack_start(apply, False, False, 0)
    box.pack_start(msg, False, False, 0)
    return box


_LAUNCH_PREFIX = "hyprcore-launch "
_BIND_LINE = re.compile(r"^(bind\w*|unbind)\s*=\s*(.*)$")
_LUA_BIND_HEAD = re.compile(r'^hl\.bind\(\s*"((?:\\.|[^"\\])*)"\s*,\s*hl\.dsp\.exec_cmd\(')
_MODIFIER_KEYS = {
    "Control_L",
    "Control_R",
    "Alt_L",
    "Alt_R",
    "Super_L",
    "Super_R",
    "Shift_L",
    "Shift_R",
    "Meta_L",
    "Meta_R",
    "ISO_Level3_Shift",
    "Caps_Lock",
    "Num_Lock",
}


def _binds_conf_path() -> Path:
    for path in (
        Path.home() / "configs" / "hypr" / "binds-personal.lua",
        Path.home() / ".config" / "hypr" / "binds-personal.lua",
    ):
        if path.is_file():
            return path
    return Path.home() / "configs" / "hypr" / "binds-personal.lua"


def _lua_unquote(text: str, start: int) -> tuple[str, int] | None:
    if start >= len(text) or text[start] != '"':
        return None
    out = []
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            if i + 1 >= len(text):
                return None
            out.append(text[i + 1])
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return None


def _lua_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _split_lua_chord(chord: str) -> tuple[str, str]:
    parts = [part for part in chord.replace("+", " ").split() if part]
    if not parts:
        return "", ""
    return " ".join(parts[:-1]), parts[-1]


def _parse_lua_bind_line(line: str) -> dict | None:
    raw = line.rstrip("\n")
    if raw[:1].isspace():
        return None
    match = _LUA_BIND_HEAD.match(raw)
    if match is None:
        return None
    parsed = _lua_unquote(raw, match.end())
    if parsed is None:
        return None
    command, _end = parsed
    chord = match.group(1).replace('\\"', '"')
    if "mouse:" in chord or "MOD2" in chord.split():
        return None
    mods, key = _split_lua_chord(chord)
    if not key:
        return None
    return {
        "kind": "bind",
        "mods": mods,
        "key": key,
        "dispatcher": "exec",
        "args": command,
        "lua": True,
        "chord": chord,
    }


def _parse_bind_line(line: str) -> dict | None:
    lua_item = _parse_lua_bind_line(line)
    if lua_item is not None:
        return lua_item
    match = _BIND_LINE.match(line.strip())
    if match is None:
        return None
    # Only the first three commas are structural. The command keeps its own.
    parts = match.group(2).split(",", 3)
    while len(parts) < 4:
        parts.append("")
    mods, key, dispatcher, args = (part.strip() for part in parts)
    return {
        "kind": match.group(1),
        "mods": mods,
        "key": key,
        "dispatcher": dispatcher,
        "args": args,
        "lua": False,
    }


def _command_from_bind(item: dict) -> str:
    args = item.get("args") or ""
    dispatcher = item.get("dispatcher") or ""
    if dispatcher == "exec" and args.startswith(_LAUNCH_PREFIX):
        return args[len(_LAUNCH_PREFIX) :].strip()
    if dispatcher == "exec":
        return args
    if dispatcher and args:
        return f"{dispatcher}, {args}"
    return dispatcher or args


def _launch_command(command: str) -> str:
    command = command.strip()
    if command.startswith(_LAUNCH_PREFIX):
        return command
    return _LAUNCH_PREFIX + command


def _saved_command(command: str) -> str:
    command = command.strip()
    if command.startswith((_LAUNCH_PREFIX, "bash ", "sh ", "env ", "/")):
        return command
    return _launch_command(command)


def _format_bind(mods: str, key: str, command: str, lua: bool = False, mod2: bool = False) -> str:
    mods = " ".join(mods.split())
    key = " ".join(key.split())
    command = command.strip()
    if lua:
        chord_parts = [part for part in mods.split() if part and part != "MOD2"]
        if mod2:
            chord_parts.append("MOD2")
        chord_parts.append(key)
        return (
            f"hl.bind({_lua_quote(' + '.join(chord_parts))}, "
            f"hl.dsp.exec_cmd({_lua_quote(_saved_command(command))}))"
        )
    if command.startswith(_LAUNCH_PREFIX):
        command = command[len(_LAUNCH_PREFIX) :].strip()
    return f"bind = {mods}, {key}, exec, hyprcore-launch {command}"


def _lua_mod2_chord(mods: str, key: str) -> str:
    parts = [part for part in mods.split() if part and part != "MOD2"]
    parts.append("MOD2")
    parts.append(key)
    return " + ".join(parts)


def _bind_rows(text: str) -> list[tuple[int, dict]]:
    rows = []
    for index, line in enumerate(text.splitlines()):
        item = _parse_bind_line(line)
        if item is not None and item["key"]:
            rows.append((index, item))
    return rows


def keyboard_page() -> Gtk.Widget:
    box = _page()
    path = _binds_conf_path()
    lua_file = path.suffix == ".lua"
    box.pack_start(_section("Custom shortcuts"), False, False, 0)
    box.pack_start(
        _note("Record ignores Num Lock, so one shortcut works either way."),
        False,
        False,
        0,
    )
    box.pack_start(_note(str(path)), False, False, 0)

    search = Gtk.Entry()
    search.set_placeholder_text("Filter shortcuts")
    search.set_hexpand(True)
    box.pack_start(search, False, False, 0)

    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.SINGLE)
    lst.get_style_context().add_class("hyprcore-list")
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-list-frame")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_size_request(-1, 220)
    scroll.set_vexpand(True)
    scroll.add(lst)
    box.pack_start(scroll, True, True, 0)

    chords = Gtk.Entry()
    chords.set_text("CTRL SUPER ALT")
    chords.set_hexpand(True)
    key = Gtk.Entry()
    key.set_placeholder_text("backslash")
    key.set_hexpand(True)
    command = Gtk.Entry()
    command.set_placeholder_text("gtk-photos")
    command.set_hexpand(True)
    record = _button("Record")
    form = Gtk.Grid()
    form.set_column_spacing(8)
    form.set_row_spacing(8)
    form.set_margin_top(8)

    def _labeled(row: int, caption: str, widget, extra=None) -> None:
        cap = Gtk.Label(label=caption, xalign=0.0)
        cap.set_width_chars(10)
        form.attach(cap, 0, row, 1, 1)
        if extra is None:
            form.attach(widget, 1, row, 2, 1)
            return
        slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        slot.pack_start(widget, True, True, 0)
        slot.pack_start(extra, False, False, 0)
        form.attach(slot, 1, row, 2, 1)

    _labeled(0, "Chords", chords)
    _labeled(1, "Key", key, record)
    _labeled(2, "Command", command)
    box.pack_start(form, False, False, 0)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    add = _button("Add")
    remove = _button("Remove")
    save = _button("Save")
    actions.pack_start(add, False, False, 0)
    actions.pack_start(remove, False, False, 0)
    actions.pack_start(save, False, False, 0)
    box.pack_start(actions, False, False, 0)
    msg = _note("")
    box.pack_start(msg, False, False, 0)

    state = {"line": None, "capture": False, "loading": False, "rows": []}

    def _read() -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            msg.set_text(str(exc))
            return ""

    def _write(text: str) -> bool:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            msg.set_text(str(exc))
            return False
        ok, out = _run(["hyprctl", "reload"], timeout=8)
        msg.set_text("Saved" if ok else "Saved, reload failed: " + (out or "hyprctl"))
        return True

    def _selected_index() -> int | None:
        row = lst.get_selected_row()
        if row is None:
            return None
        return getattr(row, "_line", None)

    def _fill(item: dict | None) -> None:
        if item is None:
            chords.set_text("CTRL SUPER ALT")
            key.set_text("")
            command.set_text("")
            return
        chords.set_text(item["mods"])
        key.set_text(item["key"])
        command.set_text(_command_from_bind(item))

    def _refresh(select_line: int | None = None) -> None:
        state["loading"] = True
        for child in list(lst.get_children()):
            lst.remove(child)
        query = search.get_text().strip().casefold()
        shown = []
        for index, item in _bind_rows(_read()):
            chord = f"{item['mods']} + {item['key']}".strip()
            command = _command_from_bind(item)
            label = f"{chord}    {command}"
            if item["kind"] != "bind":
                label = f"{item['kind']}  {label}"
                chord = f"{item['kind']}  {chord}"
            if query and query not in label.casefold():
                continue
            row = Gtk.ListBoxRow()
            row.get_style_context().add_class("hyprcore-list-row")
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            lab = Gtk.Label(label=chord, xalign=0.0)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            lab.get_style_context().add_class("hyprcore-row-title")
            desc = Gtk.Label(label=command, xalign=0.0)
            desc.set_ellipsize(Pango.EllipsizeMode.END)
            desc.get_style_context().add_class("hyprcore-row-desc")
            text.pack_start(lab, False, False, 0)
            text.pack_start(desc, False, False, 0)
            row.add(text)
            row._line = index  # type: ignore[attr-defined]
            row._item = item  # type: ignore[attr-defined]
            lst.add(row)
            shown.append(row)
        lst.show_all()
        state["rows"] = shown
        state["loading"] = False
        if select_line is None:
            return
        for row in shown:
            if getattr(row, "_line", None) == select_line:
                lst.select_row(row)
                return

    def _on_select(_lb, row) -> None:
        if state["loading"] or row is None:
            return
        state["line"] = getattr(row, "_line", None)
        _fill(getattr(row, "_item", None))

    def _add(*_a) -> None:
        state["line"] = None
        state["capture"] = False
        record.set_label("Record")
        lst.unselect_all()
        _fill(None)
        command.grab_focus()
        msg.set_text("New shortcut")

    def _remove(*_a) -> None:
        index = _selected_index()
        if index is None:
            msg.set_text("Select a shortcut to remove")
            return
        lines = _read().splitlines(keepends=True)
        if index >= len(lines):
            msg.set_text("That shortcut is no longer in the file")
            _refresh()
            return
        gone = lines[index].strip()
        drop = {index}
        item = _parse_bind_line(lines[index])
        if lua_file and item is not None:
            twin = _lua_mod2_chord(item["mods"], item["key"])
            for other, line in enumerate(lines):
                parsed = _lua_unquote(line, line.find('"')) if 'hl.bind(' in line else None
                if parsed and parsed[0] == twin:
                    drop.add(other)
        for drop_at in sorted(drop, reverse=True):
            del lines[drop_at]
        if _write("".join(lines)):
            msg.set_text("Removed " + gone)
            state["line"] = None
            _fill(None)
            _refresh()

    def _save(*_a) -> None:
        mods = chords.get_text().strip()
        key_name = key.get_text().strip()
        cmd = command.get_text().strip()
        if not mods or not key_name or not cmd:
            msg.set_text("Chords, key, and command are required")
            return
        if "\n" in cmd or "\n" in mods or "\n" in key_name:
            msg.set_text("Keep each field on one line")
            return
        formatted = _format_bind(mods, key_name, cmd, lua=lua_file) + "\n"
        twin = _format_bind(mods, key_name, cmd, lua=True, mod2=True) + "\n" if lua_file else ""
        lines = _read().splitlines(keepends=True)
        index = state["line"]
        old_item = None
        if index is not None and 0 <= index < len(lines):
            old_item = _parse_bind_line(lines[index])
        if index is None:
            insert_at = len(lines)
            if lua_file:
                for pos, line in enumerate(lines):
                    if line.startswith("hl.bind("):
                        insert_at = pos + 1
            if lines and insert_at == len(lines) and lines and not lines[-1].endswith("\n"):
                lines[-1] = lines[-1] + "\n"
            lines.insert(insert_at, formatted)
            index = insert_at
            if twin:
                lines.insert(insert_at + 1, twin)
        elif index >= len(lines) or old_item is None:
            msg.set_text("That shortcut is no longer in the file")
            _refresh()
            return
        else:
            newline = "\n" if lines[index].endswith("\n") else ""
            lines[index] = formatted.rstrip("\n") + (newline or "\n")
            if lua_file:
                old_twin = _lua_mod2_chord(old_item["mods"], old_item["key"])
                twin_at = None
                for pos, line in enumerate(lines):
                    parsed = _lua_unquote(line, line.find('"')) if "hl.bind(" in line else None
                    if parsed and parsed[0] == old_twin:
                        twin_at = pos
                        break
                if twin_at is None:
                    lines.insert(index + 1, twin)
                else:
                    twin_nl = "\n" if lines[twin_at].endswith("\n") else ""
                    lines[twin_at] = twin.rstrip("\n") + (twin_nl or "\n")
        if not _write("".join(lines)):
            return
        state["line"] = index
        _refresh(index)

    def _record(*_a) -> None:
        state["capture"] = True
        record.set_label("Press keys")
        key.grab_focus()
        msg.set_text("Press the shortcut. Num Lock is ignored.")

    def _on_key(_entry, event) -> bool:
        if not state["capture"]:
            return False
        name = str(Gdk.keyval_name(event.keyval) or "")
        if not name or name in _MODIFIER_KEYS:
            return True
        flags = event.state
        mods = []
        if flags & Gdk.ModifierType.CONTROL_MASK:
            mods.append("CTRL")
        if flags & Gdk.ModifierType.MOD4_MASK:
            mods.append("SUPER")
        if flags & Gdk.ModifierType.MOD1_MASK:
            mods.append("ALT")
        if flags & Gdk.ModifierType.SHIFT_MASK:
            mods.append("SHIFT")
        if len(name) == 1:
            name = name.upper()
        chords.set_text(" ".join(mods))
        key.set_text(name)
        state["capture"] = False
        record.set_label("Record")
        msg.set_text(f"{' '.join(mods)} + {name}")
        return True

    search.connect("changed", lambda *_a: _refresh(state["line"]))
    lst.connect("row-selected", _on_select)
    add.connect("clicked", _add)
    remove.connect("clicked", _remove)
    save.connect("clicked", _save)
    record.connect("clicked", _record)
    key.connect("key-press-event", _on_key)
    _refresh()

    expander = Gtk.Expander(label="Keyboard options")
    expander.set_expanded(False)
    expander.get_style_context().add_class("hyprcore-expander")
    expander.add(_keyboard_options())
    box.pack_start(expander, False, False, 0)
    return box


def shortcuts_page() -> Gtk.Widget:
    return keyboard_page()


_WEATHER_PREFS = Path.home() / ".config" / "hyprcore" / "weather.json"
_WEATHER_API = "https://api.weatherapi.com/v1/forecast.json"
_WEATHER_SIGNUP = "https://www.weatherapi.com/signup.aspx"


class _WeatherError(Exception):
    pass


def _weather_read() -> dict:
    if not _WEATHER_PREFS.is_file():
        return {"location": "", "api_key": ""}
    try:
        data = json.loads(_WEATHER_PREFS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"location": "", "api_key": ""}
    if not isinstance(data, dict):
        return {"location": "", "api_key": ""}
    return {
        "location": str(data.get("location") or "").strip(),
        "api_key": str(data.get("api_key") or "").strip(),
    }


def _weather_write(location: str, api_key: str) -> None:
    _WEATHER_PREFS.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"location": location, "api_key": api_key}, indent=2) + "\n"
    tmp = _WEATHER_PREFS.with_suffix(".json.tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(_WEATHER_PREFS)
    os.chmod(_WEATHER_PREFS, 0o600)


def _weather_sync_waybar() -> tuple[bool, str]:
    """Reload Waybar so weather appears only when a key is saved and enabled."""
    return _waybar_restart()


def _weather_error_message(body: str) -> str:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return ""
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        return str(data["error"].get("message") or "").strip()
    return ""


def _weather_fetch(location: str, api_key: str) -> dict:
    import urllib.error
    import urllib.parse
    import urllib.request

    query = urllib.parse.urlencode(
        {"key": api_key, "q": location, "days": "3", "aqi": "no", "alerts": "no"}
    )
    req = urllib.request.Request(
        f"{_WEATHER_API}?{query}",
        headers={"User-Agent": "hyprcore-settings"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        message = _weather_error_message(detail)
        if exc.code in (401, 403):
            raise _WeatherError(message or "API key was rejected.") from exc
        raise _WeatherError(message or f"Weather request failed ({exc.code}).") from exc
    except urllib.error.URLError as exc:
        raise _WeatherError("Could not reach weatherapi.com.") from exc
    except TimeoutError as exc:
        raise _WeatherError("Weather request timed out.") from exc
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise _WeatherError("Could not read the weather response.") from exc
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        raise _WeatherError(str(data["error"].get("message") or "Weather request failed."))
    if not isinstance(data, dict):
        raise _WeatherError("Could not read the weather response.")
    return data


def _weather_temp(value) -> str:
    try:
        return f"{float(value):.0f}°"
    except (TypeError, ValueError):
        return "—"



def _weather_glyph(code, is_day: bool = True) -> str:
    """Symbols Nerd Font weather icon for a WeatherAPI condition code."""
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = 0
    icons = {
        1000: ("", ""),
        1003: ("", ""),
        1006: ("", ""),
        1009: ("", ""),
        1030: ("", ""),
        1063: ("", ""),
        1066: ("", ""),
        1069: ("", ""),
        1072: ("", ""),
        1087: ("", ""),
        1114: ("", ""),
        1117: ("", ""),
        1135: ("", ""),
        1147: ("", ""),
        1150: ("", ""),
        1153: ("", ""),
        1168: ("", ""),
        1171: ("", ""),
        1180: ("", ""),
        1183: ("", ""),
        1186: ("", ""),
        1189: ("", ""),
        1192: ("", ""),
        1195: ("", ""),
        1198: ("", ""),
        1201: ("", ""),
        1204: ("", ""),
        1207: ("", ""),
        1210: ("", ""),
        1213: ("", ""),
        1216: ("", ""),
        1219: ("", ""),
        1222: ("", ""),
        1225: ("", ""),
        1237: ("", ""),
        1240: ("", ""),
        1243: ("", ""),
        1246: ("", ""),
        1249: ("", ""),
        1252: ("", ""),
        1255: ("", ""),
        1258: ("", ""),
        1261: ("", ""),
        1264: ("", ""),
        1273: ("", ""),
        1276: ("", ""),
        1279: ("", ""),
        1282: ("", ""),
    }
    pair = icons.get(code, ("", ""))
    return pair[0] if is_day else pair[1]


def _weather_icon_font(lbl) -> None:
    try:
        lbl.override_font(Pango.FontDescription("Symbols Nerd Font 14"))
    except Exception:
        pass


def weather_page() -> Gtk.Widget:
    box = _page()
    box.set_vexpand(True)
    if not getattr(weather_page, "_css", False):
        provider = Gtk.CssProvider()
        provider.load_from_data(
            b"box.hyprcore-hour-strip {"
            b" border-radius: 18px;"
            b" padding: 10px 8px;"
            b" background-color: rgba(0, 0, 0, 0.28);"
            b"}"
            b"box.hyprcore-hour-strip label { background: none; }"
            b"box.hyprcore-weather-page { margin: 8px 8px 12px 8px; padding: 0; }"
            b"box.hyprcore-weather-page box.hyprcore-card {"
            b" padding: 10px 16px;"
            b" margin-top: 0;"
            b" margin-bottom: 0;"
            b"}"
            b"box.hyprcore-weather-page label.hyprcore-heading {"
            b" margin-top: 10px;"
            b" margin-bottom: 4px;"
            b"}"
        )
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            weather_page._css = True

    box.get_style_context().add_class("hyprcore-weather-page")
    box.set_margin_top(0)
    box.set_margin_bottom(4)
    place = Gtk.Label(label="—", xalign=0.0)
    place.get_style_context().add_class("hyprcore-heading")
    box.pack_start(place, False, False, 0)

    current = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    current.set_valign(Gtk.Align.CENTER)
    current.set_hexpand(True)
    now_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    now_row.set_hexpand(True)
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    cond_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    cond_icon = Gtk.Label(label="")
    _weather_icon_font(cond_icon)
    cond_text = Gtk.Label(label="", xalign=0.0)
    cond_text.get_style_context().add_class("hyprcore-row-title")
    cond_row.pack_start(cond_icon, False, False, 0)
    cond_row.pack_start(cond_text, False, False, 0)
    feels = _note("")
    day_range = _note("")
    left.pack_start(cond_row, False, False, 0)
    left.pack_start(feels, False, False, 0)
    left.pack_start(day_range, False, False, 0)
    big = Gtk.Label(label="—")
    big.set_halign(Gtk.Align.END)
    big.set_valign(Gtk.Align.CENTER)
    try:
        big.override_font(Pango.FontDescription("DejaVu Sans 32"))
    except Exception:
        pass
    now_row.pack_start(left, True, True, 0)
    now_row.pack_start(big, False, False, 0)
    current.pack_start(now_row, False, False, 0)

    strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    strip.set_homogeneous(True)
    strip.set_hexpand(True)
    strip.get_style_context().add_class("hyprcore-hour-strip")
    hours = []
    for _i in range(6):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        temp = Gtk.Label(label="—")
        temp.set_halign(Gtk.Align.CENTER)
        icon = Gtk.Label(label="")
        icon.set_halign(Gtk.Align.CENTER)
        _weather_icon_font(icon)
        when = Gtk.Label(label="")
        when.set_halign(Gtk.Align.CENTER)
        when.get_style_context().add_class("hyprcore-subtitle")
        col.pack_start(temp, False, False, 0)
        col.pack_start(icon, False, False, 0)
        col.pack_start(when, False, False, 0)
        strip.pack_start(col, True, True, 0)
        hours.append((temp, icon, when))
    current.pack_start(strip, False, False, 0)
    msg = _note("")
    current.pack_start(msg, False, False, 0)
    box.pack_start(current, False, False, 0)

    upcoming_lbl = _section("Upcoming")
    box.pack_start(upcoming_lbl, False, False, 0)
    days_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    days_col.set_valign(Gtk.Align.CENTER)
    days_col.set_hexpand(True)
    days = []
    for _i in range(2):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_hexpand(True)
        row.get_style_context().add_class("hyprcore-pref-row")
        name = Gtk.Label(label="—", xalign=0.0)
        name.set_width_chars(4)
        icon = Gtk.Label(label="")
        _weather_icon_font(icon)
        cond = Gtk.Label(label="", xalign=0.0)
        cond.set_hexpand(True)
        cond.get_style_context().add_class("hyprcore-subtitle")
        hi = Gtk.Label(label="", xalign=1.0)
        lo = Gtk.Label(label="", xalign=1.0)
        lo.get_style_context().add_class("hyprcore-subtitle")
        row.pack_start(name, False, False, 0)
        row.pack_start(icon, False, False, 0)
        row.pack_start(cond, True, True, 0)
        row.pack_start(hi, False, False, 0)
        row.pack_start(lo, False, False, 0)
        days_col.pack_start(row, False, False, 0)
        days.append((name, icon, cond, hi, lo))
    box.pack_start(days_col, False, False, 0)

    setup_msg = _note("Add a WeatherAPI.com key to show the forecast.")
    setup_msg.set_no_show_all(True)
    box.pack_start(setup_msg, False, False, 0)

    bar_prefs = _waybar_load_modules()
    bar_toggle = _switch_row(
        "Show on Waybar",
        bar_prefs.get("show_weather", True),
        lambda on: _weather_set_waybar(on),
    )
    bar_toggle.set_no_show_all(True)
    box.pack_start(bar_toggle, False, False, 0)

    drawer_btn = _button("API key  ▸")
    box.pack_end(drawer_btn, False, False, 0)
    reveal = Gtk.Revealer()
    reveal.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    reveal.set_reveal_child(False)
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    form.set_margin_top(8)
    intro = _note("Current conditions and forecast from WeatherAPI.com.")
    link = Gtk.LinkButton.new_with_label(_WEATHER_SIGNUP, "Get a free key at weatherapi.com")
    link.set_halign(Gtk.Align.START)
    intro.set_no_show_all(True)
    link.set_no_show_all(True)
    location = Gtk.Entry()
    location.set_placeholder_text("City, ZIP, or lat,lon")
    key = Gtk.Entry()
    key.set_placeholder_text("WeatherAPI.com key")
    key.set_visibility(False)
    show = Gtk.CheckButton(label="Show key")

    def _toggle_key(btn) -> None:
        key.set_visibility(bool(btn.get_active()))

    show.connect("toggled", _toggle_key)

    def _sync_help(*_a) -> None:
        show_help = not bool(key.get_text().strip())
        intro.set_visible(show_help)
        link.set_visible(show_help)

    key.connect("changed", _sync_help)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    save = _button("Save")
    refresh = _button("Refresh")
    actions.pack_start(save, False, False, 0)
    actions.pack_start(refresh, False, False, 0)
    form.pack_start(intro, False, False, 0)
    form.pack_start(link, False, False, 0)
    form.pack_start(location, False, False, 0)
    form.pack_start(key, False, False, 0)
    form.pack_start(show, False, False, 0)
    form.pack_start(actions, False, False, 0)
    reveal.add(form)
    box.pack_end(reveal, False, False, 0)

    def _set_drawer(open_: bool) -> None:
        reveal.set_reveal_child(open_)
        drawer_btn.set_label("API key  ▾" if open_ else "API key  ▸")

    drawer_btn.connect("clicked", lambda *_a: _set_drawer(not reveal.get_reveal_child()))

    state = {"gen": 0}

    def _clear() -> None:
        place.set_text("—")
        cond_icon.set_text("")
        cond_text.set_text("")
        feels.set_text("")
        day_range.set_text("")
        big.set_text("—")
        for temp, icon, when in hours:
            temp.set_text("—")
            icon.set_text("")
            when.set_text("")
        for name, icon, cond, hi, lo in days:
            name.set_text("—")
            icon.set_text("")
            cond.set_text("")
            hi.set_text("")
            lo.set_text("")

    def _hour_label(parsed, is_now: bool) -> str:
        if is_now:
            return "Now"
        hour = parsed.hour % 12 or 12
        return f"{hour} {'AM' if parsed.hour < 12 else 'PM'}"

    def _upcoming_hours(data: dict):
        from datetime import datetime

        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        found = []
        block = data.get("forecast") if isinstance(data.get("forecast"), dict) else {}
        for day in block.get("forecastday") or []:
            if not isinstance(day, dict):
                continue
            for hour in day.get("hour") or []:
                if not isinstance(hour, dict):
                    continue
                raw = str(hour.get("time") or "")
                try:
                    parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                if parsed < now:
                    continue
                found.append((parsed, hour))
                if len(found) >= len(hours):
                    return found
        return found

    def _apply_data(data: dict) -> None:
        from datetime import datetime

        loc = data.get("location") if isinstance(data.get("location"), dict) else {}
        parts = [str(loc.get("name") or "").strip(), str(loc.get("region") or "").strip()]
        parts = [part for part in parts if part]
        place.set_text(", ".join(parts) or "Weather")
        cur = data.get("current") if isinstance(data.get("current"), dict) else {}
        cond = cur.get("condition") if isinstance(cur.get("condition"), dict) else {}
        raw_day = cur.get("is_day")
        is_day = True if raw_day is None else bool(int(raw_day))
        cond_icon.set_text(_weather_glyph(cond.get("code"), is_day))
        cond_text.set_text(str(cond.get("text") or "Unknown").strip())
        feels.set_text(f"Feels like {_weather_temp(cur.get('feelslike_f'))}")
        big.set_text(_weather_temp(cur.get("temp_f")))
        block = data.get("forecast") if isinstance(data.get("forecast"), dict) else {}
        forecast_days = block.get("forecastday") if isinstance(block.get("forecastday"), list) else []
        today_block = forecast_days[0] if forecast_days and isinstance(forecast_days[0], dict) else {}
        info = today_block.get("day") if isinstance(today_block.get("day"), dict) else {}
        day_range.set_text(
            f"{_weather_temp(info.get('maxtemp_f'))}  ·  {_weather_temp(info.get('mintemp_f'))}"
        )
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        slots = _upcoming_hours(data)
        for index, (temp, icon, when) in enumerate(hours):
            if index >= len(slots):
                temp.set_text("")
                icon.set_text("")
                when.set_text("")
                continue
            parsed, hour = slots[index]
            hour_cond = hour.get("condition") if isinstance(hour.get("condition"), dict) else {}
            hour_day = hour.get("is_day")
            hour_is_day = True if hour_day is None else bool(int(hour_day))
            temp.set_text(_weather_temp(hour.get("temp_f")))
            icon.set_text(_weather_glyph(hour_cond.get("code"), hour_is_day))
            when.set_text(_hour_label(parsed, parsed == now))
        from datetime import date

        today = date.today()
        upcoming = []
        for day in forecast_days:
            if not isinstance(day, dict):
                continue
            raw = str(day.get("date") or "").strip()
            try:
                parsed_day = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError:
                continue
            if parsed_day <= today:
                continue
            info = day.get("day") if isinstance(day.get("day"), dict) else {}
            day_cond = info.get("condition") if isinstance(info.get("condition"), dict) else {}
            upcoming.append((parsed_day, info, day_cond))
        for index, (name, icon, cond, hi, lo) in enumerate(days):
            if index >= len(upcoming):
                name.set_text("")
                icon.set_text("")
                cond.set_text("")
                hi.set_text("")
                lo.set_text("")
                continue
            parsed_day, info, day_cond = upcoming[index]
            name.set_text(parsed_day.strftime("%a"))
            icon.set_text(_weather_glyph(day_cond.get("code"), True))
            cond.set_text(str(day_cond.get("text") or "").strip() or "—")
            hi.set_text(_weather_temp(info.get("maxtemp_f")))
            lo.set_text(_weather_temp(info.get("mintemp_f")))

    def _set_forecast_visible(visible: bool) -> None:
        for widget in (place, current, upcoming_lbl, days_col, bar_toggle):
            widget.set_no_show_all(not visible)
            widget.set_visible(visible)
        setup_msg.set_visible(not visible)
        refresh.set_visible(visible)

    def _weather_set_waybar(on: bool) -> None:
        prefs = _waybar_load_modules()
        prefs["show_weather"] = bool(on)
        try:
            _waybar_write_modules(prefs)
        except OSError as exc:
            setup_msg.set_text(str(exc))
            return
        ok, out = _weather_sync_waybar()
        if not ok:
            setup_msg.set_text(out or "Waybar did not reload.")

    def _refresh(*_a) -> None:
        loc = location.get_text().strip()
        api_key = key.get_text().strip()
        state["gen"] += 1
        gen = state["gen"]
        saved_key = bool(_weather_read().get("api_key"))
        _set_forecast_visible(saved_key)
        if not api_key:
            _clear()
            setup_msg.set_text("Add a WeatherAPI.com key to show the forecast.")
            setup_msg.set_visible(True)
            _set_drawer(True)
            return
        if not loc:
            _clear()
            msg.set_text("Enter a city, ZIP, or lat,lon.")
            _set_drawer(True)
            return
        msg.set_text("Loading weather…")

        def _work() -> None:
            try:
                data = _weather_fetch(loc, api_key)
                err = ""
            except _WeatherError as exc:
                data = None
                err = str(exc)
            except Exception:
                data = None
                err = "Could not read the weather response."

            def _done() -> bool:
                if state["gen"] != gen:
                    return False
                if err or not isinstance(data, dict):
                    _clear()
                    msg.set_text(err or "Could not read the weather response.")
                    return False
                _apply_data(data)
                msg.set_text("")
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_work, daemon=True).start()

    def _save(*_a) -> None:
        loc = location.get_text().strip()
        api_key = key.get_text().strip()
        try:
            _weather_write(loc, api_key)
        except OSError as exc:
            msg.set_text(f"Could not save weather settings: {exc}")
            return
        msg.set_text("Saved.")
        if api_key:
            _set_drawer(False)
        _set_forecast_visible(bool(api_key))
        ok, out = _weather_sync_waybar()
        if not ok:
            msg.set_text(out or "Saved, but Waybar did not reload.")
        _refresh()

    save.connect("clicked", _save)
    refresh.connect("clicked", _refresh)
    prefs = _weather_read()
    location.set_text(prefs["location"])
    key.set_text(prefs["api_key"])
    _sync_help()
    _set_forecast_visible(bool(prefs["api_key"]))
    _set_drawer(not bool(prefs["api_key"]))

    GLib.idle_add(_refresh)
    return box

_UPDATE = {
    "running": False,
    "status": "Installs available package upgrades.",
    "log": "",
    "sink": None,
}


def _update_emit(kind: str, text: str) -> None:
    """Append log text or replace the status line on the open Updates page."""
    sink = _UPDATE.get("sink")

    def _do(current=sink) -> bool:
        if _UPDATE.get("sink") is not current or current is None:
            return False
        if kind == "log":
            buf = current["buf"]
            buf.insert(buf.get_end_iter(), text)
            current["view"].scroll_to_iter(buf.get_end_iter(), 0.0, False, 0.0, 1.0)
        elif kind == "status":
            current["status"].set_text(text)
        elif kind == "idle":
            current["button"].set_sensitive(True)
        return False

    GLib.idle_add(_do)


def _run_apt(password: str, argv: list[str], on_line=None) -> int:
    cmd = ["sudo", "-k", "-S", "-p", "", "--"]
    stdbuf = "/usr/bin/stdbuf"
    if os.path.isfile(stdbuf):
        cmd.extend([stdbuf, "-oL", "-eL"])
    cmd.extend(argv)
    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    env["APT_LISTCHANGES_FRONTEND"] = "none"
    env["NEEDRESTART_MODE"] = "a"
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            bufsize=1,
        )
    except OSError as exc:
        err = str(exc) + "\n"
        if on_line is not None:
            on_line(err)
        else:
            _update_emit("log", err)
        return 127
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write(password + "\n")
        proc.stdin.close()
    except BrokenPipeError:
        pass
    for line in proc.stdout:
        if on_line is not None:
            on_line(line)
        else:
            _UPDATE["log"] += line
            _update_emit("log", line)
    return proc.wait()


def _update_worker(password: str) -> None:
    steps = (
        ("Running apt update…", ["apt", "update"], "sudo apt update"),
        (
            "Running apt upgrade…",
            [
                "apt",
                "upgrade",
                "-y",
                "--allow-downgrades",
                "-o",
                "Dpkg::Options::=--force-confdef",
                "-o",
                "Dpkg::Options::=--force-confold",
            ],
            "sudo apt upgrade -y --allow-downgrades",
        ),
    )
    ok = True
    for status, argv, shown in steps:
        _UPDATE["status"] = status
        _update_emit("status", status)
        header = f"$ {shown}\n"
        _UPDATE["log"] += header
        _update_emit("log", header)
        if _run_apt(password, argv) != 0:
            ok = False
            break
        _UPDATE["log"] += "\n"
        _update_emit("log", "\n")
    _UPDATE["running"] = False
    if ok:
        _finish_job(
            _UPDATE,
            _update_emit,
            title="Upgrade finished",
            body="All available updates were installed.",
            ok=True,
        )
    else:
        _finish_job(
            _UPDATE,
            _update_emit,
            title="Upgrade failed",
            body="Check the log for details.",
            ok=False,
        )


def _desktop_notify(title: str, body: str, *, ok: bool = True) -> None:
    icon = "dialog-information" if ok else "dialog-error"
    try:
        subprocess.Popen(
            ["notify-send", "-a", "Settings", "-i", icon, title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def _job_done_dialog(title: str, body: str) -> None:
    """Solid Done/Failed dialog. Nested loop so Settings stays open."""
    import hyprcore_choice_dialog as choice

    choice._apply_css()
    result = {"done": False}
    loop = GLib.MainLoop()
    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    win.set_title(title)
    win.set_decorated(False)
    win.set_resizable(False)
    win.get_style_context().add_class("hyprcore-choice")
    win.get_style_context().add_class("hyprcore-settings")
    choice.center_layer_window(win, 440, 220)
    release_keys = choice.hold_layer_keyboard(win)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.get_style_context().add_class("hyprcore-root")
    choice._glass_root(outer, alpha=1.0, radius=16, color="#1e1e1e")
    win.add(outer)

    def _finish(*_a):
        if result["done"]:
            return False
        result["done"] = True
        release_keys()
        loop.quit()
        return False

    head = Gtk.Label(label=title, xalign=0.0)
    head.get_style_context().add_class("hyprcore-title")
    choice.pack_title_with_close(outer, head, _finish)

    prompt = Gtk.Label(label=body, xalign=0.0)
    prompt.set_line_wrap(True)
    prompt.set_max_width_chars(42)
    prompt.get_style_context().add_class("hyprcore-subtitle")
    outer.pack_start(prompt, False, False, 0)

    ok = Gtk.Button(label="OK")
    ok.set_relief(Gtk.ReliefStyle.NONE)
    ok.set_can_default(True)
    ok.get_style_context().add_class("hyprcore-primary")
    ok.connect("clicked", _finish)
    outer.pack_start(choice._action_row(ok), False, False, 0)
    win.set_default(ok)
    win.connect(
        "key-press-event",
        lambda _w, event: _finish() if event.keyval in (Gdk.KEY_Escape, Gdk.KEY_Return) else False,
    )
    win.connect("destroy", _finish)
    win.show_all()
    win.present()
    ok.grab_focus()
    loop.run()
    if win.get_realized():
        win.hide()
    win.destroy()


def _names_line(verb: str, names: list[str]) -> str:
    if not names:
        return f"{verb} nothing."
    if len(names) == 1:
        return f"{verb} {names[0]}."
    if len(names) <= 5:
        return f"{verb} {', '.join(names)}."
    return f"{verb} {len(names)} items ({', '.join(names[:5])}…)."


def _finish_job(store: dict, emit, *, title: str, body: str, ok: bool) -> None:
    """Status, log banner, notification, and a Done dialog when apt/flatpak finishes."""
    banner = f"\n=== {title} ===\n"
    store["log"] = str(store.get("log") or "") + banner
    store["status"] = title if title.endswith(".") else f"{title}."
    emit("log", banner)
    emit("status", store["status"])
    emit("idle", "ok" if ok else "fail")
    _desktop_notify(title, body, ok=ok)
    GLib.idle_add(lambda t=title, b=body: (_job_done_dialog(t, b), False)[1])


def _ask_sudo_password(
    prompt_text: str = "Enter your sudo password to upgrade.",
    confirm: str = "Upgrade",
) -> str | None:
    """Modal password dialog. Uses its own loop so closing it leaves Settings open."""
    import hyprcore_choice_dialog as choice

    choice._apply_css()
    result: dict = {"value": None, "done": False}
    loop = GLib.MainLoop()
    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    win.set_title("Sudo password")
    win.set_decorated(False)
    win.set_resizable(False)
    win.get_style_context().add_class("hyprcore-choice")
    win.get_style_context().add_class("hyprcore-settings")
    choice.center_layer_window(win, 440, 230)
    release_keys = choice.hold_layer_keyboard(win)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.get_style_context().add_class("hyprcore-root")
    choice._glass_root(outer, alpha=1.0, radius=16, color="#1e1e1e")
    win.add(outer)

    def _finish(value: str | None):
        if result["done"]:
            return False
        result["done"] = True
        result["value"] = value
        release_keys()
        loop.quit()
        return False

    title = Gtk.Label(label="Sudo password", xalign=0.0)
    title.get_style_context().add_class("hyprcore-title")
    choice.pack_title_with_close(outer, title, lambda: _finish(None))

    prompt = Gtk.Label(label=prompt_text, xalign=0.0)
    prompt.set_line_wrap(True)
    prompt.set_max_width_chars(42)
    prompt.get_style_context().add_class("hyprcore-subtitle")
    outer.pack_start(prompt, False, False, 0)

    ent = Gtk.Entry()
    ent.set_visibility(False)
    ent.set_activates_default(True)
    ent.get_style_context().add_class("hyprcore-entry")
    try:
        ent.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    except Exception:
        pass
    outer.pack_start(ent, False, False, 0)

    cancel = Gtk.Button(label="Cancel")
    cancel.set_relief(Gtk.ReliefStyle.NONE)
    cancel.set_focus_on_click(False)
    cancel.get_style_context().add_class("hyprcore-secondary")
    upgrade = Gtk.Button(label=confirm)
    upgrade.set_relief(Gtk.ReliefStyle.NONE)
    upgrade.set_focus_on_click(False)
    upgrade.get_style_context().add_class("hyprcore-primary")
    upgrade.set_can_default(True)

    def _ok(*_a) -> None:
        if not ent.get_text():
            ent.grab_focus()
            return
        _finish(ent.get_text())

    cancel.connect("clicked", lambda *_: _finish(None))
    upgrade.connect("clicked", _ok)
    ent.connect("activate", _ok)
    outer.pack_start(choice._action_row(cancel, upgrade), False, False, 0)
    win.set_default(upgrade)
    win.connect(
        "key-press-event",
        lambda _w, event: _finish(None) if event.keyval == Gdk.KEY_Escape else False,
    )
    win.connect("destroy", lambda *_: _finish(None))
    win.show_all()
    win.present()
    ent.grab_focus()
    loop.run()
    if win.get_realized():
        win.hide()
    win.destroy()
    return result["value"]


def updates_page() -> Gtk.Widget:
    box = _page()
    box.pack_start(
        _note("Runs apt update, then installs available upgrades."),
        False,
        False,
        0,
    )
    button = _button("Upgrade")
    box.pack_start(button, False, False, 0)
    status = _note(_UPDATE["status"])
    box.pack_start(status, False, False, 0)

    buf = Gtk.TextBuffer()
    if _UPDATE["log"]:
        buf.set_text(_UPDATE["log"])
    view = Gtk.TextView.new_with_buffer(buf)
    view.set_editable(False)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.get_style_context().add_class("hyprcore-text")
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-well")
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    scroll.set_size_request(-1, 280)
    scroll.add(view)
    _clear_log(scroll, view)
    box.pack_start(scroll, True, True, 0)

    sink = {"buf": buf, "view": view, "status": status, "button": button}
    _UPDATE["sink"] = sink

    def _drop(*_a) -> None:
        if _UPDATE.get("sink") is sink:
            _UPDATE["sink"] = None

    box.connect("destroy", _drop)

    if _UPDATE["running"]:
        button.set_sensitive(False)

    def _start(*_a) -> None:
        if _UPDATE["running"]:
            return
        password = _ask_sudo_password()
        if not password:
            return
        _UPDATE["running"] = True
        _UPDATE["log"] = ""
        _UPDATE["status"] = "Running apt update…"
        buf.set_text("")
        status.set_text(_UPDATE["status"])
        button.set_sensitive(False)
        threading.Thread(target=_update_worker, args=(password,), daemon=True).start()

    button.connect("clicked", _start)
    return box


_SOFTWARE = {
    "running": False,
    "status": "Search Debian packages with apt, then install the ones you pick.",
    "log": "",
    "sink": None,
    "done_install": [],
    "done_remove": [],
}


def _software_emit(kind: str, text: str) -> None:
    sink = _SOFTWARE.get("sink")

    def _do(current=sink) -> bool:
        if _SOFTWARE.get("sink") is not current or current is None:
            return False
        if kind == "log":
            buf = current["buf"]
            buf.insert(buf.get_end_iter(), text)
            current["view"].scroll_to_iter(buf.get_end_iter(), 0.0, False, 0.0, 1.0)
        elif kind == "status":
            current["status"].set_text(text)
        elif kind == "idle":
            current["install"].set_sensitive(True)
            current["search_btn"].set_sensitive(True)
            sync = current.get("sync_rows")
            if callable(sync):
                sync()
        elif kind == "busy":
            current["install"].set_sensitive(False)
            current["search_btn"].set_sensitive(False)
        return False

    GLib.idle_add(_do)


def _apt_search_terms(query: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for raw in (query or "").split():
        token = raw.strip().strip("\"\'")
        if not token or token.startswith("-") or len(token) > 40:
            continue
        key = token.casefold()
        if key in seen:
            continue
        seen.add(key)
        terms.append(token)
        if len(terms) >= 6:
            break
    return terms


def _apt_parse_search(output: str, limit: int) -> list[dict]:
    import re

    items: list[dict] = []
    pending: dict | None = None
    name_re = re.compile(r"^([A-Za-z0-9][A-Za-z0-9.+-]*)/\S+")

    def flush() -> None:
        nonlocal pending
        if pending is not None:
            items.append(pending)
        pending = None

    for raw in (output or "").splitlines():
        line = raw.rstrip()
        if not line or line.startswith("Sorting") or line.startswith("Full Text"):
            continue
        if line.startswith("  "):
            if pending is not None:
                extra = line.strip()
                if extra:
                    pending["desc"] = extra if not pending["desc"] else pending["desc"]
            continue
        flush()
        match = name_re.match(line)
        if not match:
            continue
        flags = ""
        if "[" in line and line.endswith("]"):
            flags = line.rsplit("[", 1)[1][:-1]
        bits = line.split()
        version = bits[1] if len(bits) > 1 else ""
        pending = {
            "name": match.group(1),
            "version": version,
            "desc": "",
            "installed": "installed" in flags.lower(),
        }
        if len(items) >= limit:
            pending = None
            break
    flush()
    return items[:limit]


def _apt_search_one(term: str, limit: int) -> list[dict]:
    import re

    env = os.environ.copy()
    env["LANG"] = "C"
    env["LC_ALL"] = "C"
    env["NO_COLOR"] = "1"
    pattern = re.escape(term)
    try:
        proc = subprocess.run(
            ["apt", "search", "-o", "APT::Color=never", "--", pattern],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=20,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from exc
    return _apt_parse_search(proc.stdout or "", limit)


def _apt_search(query: str, limit: int = 80) -> list[dict]:
    query = (query or "").strip()
    if not query or len(query) > 120:
        return []
    terms = _apt_search_terms(query)
    if not terms:
        return []
    merged: dict[str, dict] = {}
    per = max(40, limit)
    for term in terms:
        for item in _apt_search_one(term, per):
            name = str(item.get("name") or "")
            if not name:
                continue
            prev = merged.get(name)
            if prev is None:
                merged[name] = item
            elif item.get("installed"):
                prev["installed"] = True
            if item.get("desc") and not (prev or item).get("desc"):
                merged[name]["desc"] = item.get("desc")
    keys = [term.casefold() for term in terms]
    nterms = len(keys)

    def score(item: dict) -> tuple:
        name = str(item.get("name") or "").casefold()
        blob = f"{name} {item.get('desc') or ''}".casefold()
        hits = sum(1 for key in keys if key in blob)
        name_hits = sum(1 for key in keys if key in name)
        return (hits == nterms, name_hits == nterms, hits, name_hits)

    ranked = sorted(merged.values(), key=score, reverse=True)
    return ranked[:limit]

def _valid_pkg(name: str) -> bool:
    import re

    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", name or ""))


def _software_apply(password: str, install: list[str], remove: list[str]) -> None:
    def _line(text: str) -> None:
        _SOFTWARE["log"] += text
        _software_emit("log", text)

    ok_install: list[str] = []
    ok_remove: list[str] = []
    if install:
        shown = "sudo apt install -y " + " ".join(install)
        header = f"$ {shown}\n"
        _SOFTWARE["log"] += header
        _software_emit("log", header)
        argv = [
            "apt",
            "install",
            "-y",
            "-o",
            "Dpkg::Options::=--force-confdef",
            "-o",
            "Dpkg::Options::=--force-confold",
            "--",
            *install,
        ]
        if _run_apt(password, argv, on_line=_line) == 0:
            ok_install = list(install)
    if remove:
        shown = "sudo apt remove -y " + " ".join(remove)
        header = f"$ {shown}\n"
        _SOFTWARE["log"] += header
        _software_emit("log", header)
        argv = ["apt", "remove", "-y", "--", *remove]
        if _run_apt(password, argv, on_line=_line) == 0:
            ok_remove = list(remove)

    _SOFTWARE["running"] = False
    _SOFTWARE["done_install"] = ok_install
    _SOFTWARE["done_remove"] = ok_remove
    failed = (bool(install) and not ok_install) or (bool(remove) and not ok_remove)
    if not failed:
        if install and remove:
            title = "Finished"
            body = _names_line("Installed", ok_install) + " " + _names_line("Uninstalled", ok_remove)
        elif remove:
            title = "Uninstall finished"
            body = _names_line("Uninstalled", ok_remove)
        else:
            title = "Install finished"
            body = _names_line("Installed", ok_install)
    else:
        title = "Some packages failed"
        body = "Check the log for details."
    _finish_job(_SOFTWARE, _software_emit, title=title, body=body, ok=not failed)


def software_page() -> Gtk.Widget:
    box = _page()
    box.pack_start(
        _note("Tick packages to install. Untick an installed package to uninstall it."),
        False,
        False,
        0,
    )
    query = Gtk.Entry()
    query.set_placeholder_text("steam installer")
    query.get_style_context().add_class("hyprcore-entry")
    search_btn = _button("Search")
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    query.set_hexpand(True)
    row.pack_start(query, True, True, 0)
    row.pack_start(search_btn, False, False, 0)
    box.pack_start(row, False, False, 0)

    box.pack_start(_section("Packages"), False, False, 0)
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.NONE)
    lst.set_activate_on_single_click(True)
    lst.get_style_context().add_class("hyprcore-list")
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-list-frame")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    scroll.set_size_request(-1, 220)
    scroll.add(lst)
    box.pack_start(scroll, True, True, 0)

    picked = Gtk.Label(label="No packages selected.", xalign=0.0)
    picked.get_style_context().add_class("hyprcore-subtitle")
    install = _button("Install selected")
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    actions.pack_start(install, False, False, 0)
    actions.pack_start(picked, True, True, 0)
    status = _note(_SOFTWARE["status"])
    foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    foot.pack_start(actions, False, False, 0)
    foot.pack_start(status, False, False, 0)
    card = getattr(box, "_card", None)
    if card is not None:
        Gtk.Box.pack_end(card, foot, False, False, 0)
    else:
        box.pack_start(foot, False, False, 0)

    buf = Gtk.TextBuffer()
    if _SOFTWARE["log"]:
        buf.set_text(_SOFTWARE["log"])
    view = Gtk.TextView.new_with_buffer(buf)
    view.set_editable(False)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.get_style_context().add_class("hyprcore-text")
    log_scroll = Gtk.ScrolledWindow()
    log_scroll.get_style_context().add_class("hyprcore-well")
    log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    log_scroll.set_size_request(-1, 140)
    log_scroll.add(view)
    _clear_log(log_scroll, view)
    log_btn = _button("Log  ▸")
    log_reveal = Gtk.Revealer()
    log_reveal.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    log_reveal.set_reveal_child(False)
    log_reveal.add(log_scroll)
    box.pack_end(log_btn, False, False, 0)
    box.pack_end(log_reveal, False, False, 0)

    def _set_log(open_: bool) -> None:
        log_reveal.set_reveal_child(open_)
        log_btn.set_label("Log  ▾" if open_ else "Log  ▸")

    log_btn.connect("clicked", lambda *_a: _set_log(not log_reveal.get_reveal_child()))

    state = {"gen": 0, "rows": [], "ignore_toggle": False}
    sink = {
        "buf": buf,
        "view": view,
        "status": status,
        "install": install,
        "search_btn": search_btn,
        "open_log": lambda: _set_log(True),
    }
    _SOFTWARE["sink"] = sink
    if _SOFTWARE["running"]:
        install.set_sensitive(False)
        search_btn.set_sensitive(False)
        _set_log(True)

    def _drop(*_a) -> None:
        if _SOFTWARE.get("sink") is sink:
            _SOFTWARE["sink"] = None

    box.connect("destroy", _drop)

    def _to_install() -> list[str]:
        names = []
        for row in state["rows"]:
            check = getattr(row, "_check", None)
            name = str(getattr(row, "_pkg", "") or "")
            if check is None or getattr(row, "_installed", False):
                continue
            if check.get_active() and _valid_pkg(name):
                names.append(name)
        return names

    def _to_remove() -> list[str]:
        names = []
        for row in state["rows"]:
            check = getattr(row, "_check", None)
            name = str(getattr(row, "_pkg", "") or "")
            if check is None or not getattr(row, "_installed", False):
                continue
            if (not check.get_active()) and _valid_pkg(name):
                names.append(name)
        return names

    def _refresh_picked(*_a) -> None:
        if state.get("ignore_toggle"):
            return
        ins = _to_install()
        rem = _to_remove()
        if not ins and not rem:
            picked.set_text("No packages selected.")
            install.set_label("Install selected")
        elif ins and rem:
            picked.set_text(f"Install {len(ins)}, uninstall {len(rem)}")
            install.set_label("Apply selected")
        elif rem:
            if len(rem) == 1:
                picked.set_text("Uninstall " + rem[0])
            else:
                picked.set_text(
                    f"{len(rem)} packages: " + ", ".join(rem[:8]) + ("…" if len(rem) > 8 else "")
                )
            install.set_label("Uninstall selected")
        elif len(ins) == 1:
            picked.set_text(ins[0])
            install.set_label("Install selected")
        else:
            picked.set_text(
                f"{len(ins)} packages: " + ", ".join(ins[:8]) + ("…" if len(ins) > 8 else "")
            )
            install.set_label("Install selected")

    def _clear_rows() -> None:
        for child in list(lst.get_children()):
            lst.remove(child)
            child.destroy()
        state["rows"] = []
        _refresh_picked()

    def _add_row(item: dict) -> None:
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("hyprcore-list-row")
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        check = Gtk.CheckButton()
        check.set_valign(Gtk.Align.CENTER)
        installed = bool(item.get("installed"))
        check.set_active(installed)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title = Gtk.Label(label=str(item.get("name") or ""), xalign=0.0)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.get_style_context().add_class("hyprcore-row-title")
        base_desc = str(item.get("desc") or "").strip()
        version = str(item.get("version") or "").strip()
        if installed:
            extra = "Installed" + (f"  ·  {base_desc}" if base_desc else "")
        elif version:
            extra = f"{version}" + (f"  ·  {base_desc}" if base_desc else "")
        else:
            extra = base_desc
        desc = Gtk.Label(label=extra, xalign=0.0)
        desc.set_ellipsize(Pango.EllipsizeMode.END)
        desc.get_style_context().add_class("hyprcore-row-desc")
        text.pack_start(title, False, False, 0)
        text.pack_start(desc, False, False, 0)
        inner.pack_start(check, False, False, 0)
        inner.pack_start(text, True, True, 0)
        if installed:
            badge = Gtk.Label(label="Installed")
            badge.get_style_context().add_class("hyprcore-badge")
            badge.set_valign(Gtk.Align.CENTER)
            inner.pack_end(badge, False, False, 0)
        row.add(inner)
        row._pkg = str(item.get("name") or "")  # type: ignore[attr-defined]
        row._check = check  # type: ignore[attr-defined]
        row._installed = installed  # type: ignore[attr-defined]
        row._base_desc = base_desc  # type: ignore[attr-defined]
        row._version = version  # type: ignore[attr-defined]
        row._desc = desc  # type: ignore[attr-defined]
        check.connect("toggled", _refresh_picked)
        lst.add(row)
        state["rows"].append(row)

    def _fill(items: list[dict], err: str) -> None:
        _clear_rows()
        if err:
            status.set_text(err)
            return
        if not items:
            status.set_text("No packages matched.")
            return
        for item in items:
            _add_row(item)
        lst.show_all()
        status.set_text(f"{len(items)} package{'s' if len(items) != 1 else ''}.")
        _refresh_picked()

    def _search(*_a) -> None:
        if _SOFTWARE["running"]:
            return
        needle = query.get_text().strip()
        if not needle:
            status.set_text("Type a package name, then search.")
            return
        state["gen"] += 1
        gen = state["gen"]
        status.set_text("Searching…")
        search_btn.set_sensitive(False)

        def _work() -> None:
            try:
                items = _apt_search(needle)
                err = ""
            except Exception as exc:
                items = []
                err = str(exc) or "Search failed."

            def _done() -> bool:
                if state["gen"] != gen:
                    return False
                search_btn.set_sensitive(True)
                _fill(items, err)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_work, daemon=True).start()

    def _set_row_installed(row, installed: bool) -> None:
        row._installed = installed  # type: ignore[attr-defined]
        check = getattr(row, "_check", None)
        desc = getattr(row, "_desc", None)
        base = str(getattr(row, "_base_desc", "") or "")
        version = str(getattr(row, "_version", "") or "")
        state["ignore_toggle"] = True
        if check is not None:
            check.set_active(installed)
        state["ignore_toggle"] = False
        if installed:
            extra = "Installed" + (f"  ·  {base}" if base else "")
        elif version:
            extra = f"{version}" + (f"  ·  {base}" if base else "")
        else:
            extra = base
        if desc is not None:
            desc.set_text(extra)

    def _sync_rows() -> None:
        done_install = set(_SOFTWARE.get("done_install") or [])
        done_remove = set(_SOFTWARE.get("done_remove") or [])
        if not done_install and not done_remove:
            _refresh_picked()
            return
        for row in state["rows"]:
            name = str(getattr(row, "_pkg", "") or "")
            if name in done_install:
                _set_row_installed(row, True)
            elif name in done_remove:
                _set_row_installed(row, False)
        _SOFTWARE["done_install"] = []
        _SOFTWARE["done_remove"] = []
        _refresh_picked()

    sink["sync_rows"] = _sync_rows

    def _toggle(_lb, row) -> None:
        if _SOFTWARE["running"]:
            return
        check = getattr(row, "_check", None)
        if check is not None:
            check.set_active(not check.get_active())

    def _install(*_a) -> None:
        if _SOFTWARE["running"]:
            return
        names = _to_install()
        remove = _to_remove()
        if not names and not remove:
            status.set_text("Tick packages to install, or untick installed ones to uninstall.")
            return
        if names and remove:
            prompt = (
                f"Enter your sudo password to install {len(names)} and "
                f"uninstall {len(remove)} package{'s' if (len(names) + len(remove)) != 1 else ''}."
            )
            confirm = "Apply"
            busy = "Applying…"
        elif remove:
            prompt = (
                f"Enter your sudo password to uninstall {len(remove)} "
                f"package{'s' if len(remove) != 1 else ''}."
            )
            confirm = "Uninstall"
            busy = "Uninstalling…"
        else:
            prompt = (
                f"Enter your sudo password to install {len(names)} "
                f"package{'s' if len(names) != 1 else ''}."
            )
            confirm = "Install"
            busy = "Installing…"
        password = _ask_sudo_password(prompt, confirm)
        if not password:
            return
        _SOFTWARE["running"] = True
        _SOFTWARE["log"] = ""
        _SOFTWARE["status"] = busy
        _SOFTWARE["done_install"] = []
        _SOFTWARE["done_remove"] = []
        buf.set_text("")
        status.set_text(_SOFTWARE["status"])
        search_btn.set_sensitive(False)
        install.set_sensitive(False)
        _set_log(True)
        threading.Thread(
            target=_software_apply, args=(password, names, remove), daemon=True
        ).start()

    lst.connect("row-activated", _toggle)
    search_btn.connect("clicked", _search)
    query.connect("activate", _search)
    install.connect("clicked", _install)
    return box



def _run_logged(argv: list[str], on_line=None, password: str | None = None) -> int:
    """Stream a command's output. Uses sudo -S when password is set."""
    if password:
        return _run_apt(password, argv, on_line=on_line)
    cmd = list(argv)
    stdbuf = "/usr/bin/stdbuf"
    if os.path.isfile(stdbuf):
        cmd = [stdbuf, "-oL", "-eL", *cmd]
    env = os.environ.copy()
    env["LANG"] = "C"
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            bufsize=1,
        )
    except OSError as exc:
        err = str(exc) + "\n"
        if on_line is not None:
            on_line(err)
        return 127
    assert proc.stdout is not None
    for line in proc.stdout:
        if on_line is not None:
            on_line(line)
    return proc.wait()


def _flatpak_bin() -> str:
    for cand in ("/usr/bin/flatpak", "/usr/local/bin/flatpak"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return "flatpak"


def _valid_flatpak_id(name: str) -> bool:
    import re

    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,200}", name or "")) and "." in (name or "")


_FLATPAK = {
    "running": False,
    "status": "Search Flathub, tick apps to install, untick installed ones to uninstall.",
    "log": "",
    "sink": None,
    "done_install": [],
    "done_remove": [],
}


def _flatpak_emit(kind: str, text: str) -> None:
    sink = _FLATPAK.get("sink")

    def _do(current=sink) -> bool:
        if _FLATPAK.get("sink") is not current or current is None:
            return False
        if kind == "log":
            buf = current["buf"]
            buf.insert(buf.get_end_iter(), text)
            current["view"].scroll_to_iter(buf.get_end_iter(), 0.0, False, 0.0, 1.0)
        elif kind == "status":
            current["status"].set_text(text)
        elif kind == "idle":
            current["install"].set_sensitive(True)
            current["search_btn"].set_sensitive(True)
            sync = current.get("sync_rows")
            if callable(sync):
                sync()
        elif kind == "busy":
            current["install"].set_sensitive(False)
            current["search_btn"].set_sensitive(False)
        return False

    GLib.idle_add(_do)


def _flatpak_parse_rows(output: str, *, kind: str) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for raw in (output or "").splitlines():
        line = raw.rstrip()
        if not line or line.startswith("No matches") or line.startswith("Looking for"):
            continue
        parts = line.split("\t")
        appid = (parts[0] if parts else "").strip()
        if not _valid_flatpak_id(appid) or appid in seen:
            continue
        seen.add(appid)
        name = parts[1].strip() if len(parts) > 1 else appid
        version = parts[2].strip() if len(parts) > 2 else ""
        if kind == "list":
            origin = parts[3].strip() if len(parts) > 3 else "flathub"
            installation = (parts[4].strip() if len(parts) > 4 else "system").casefold()
            desc = parts[5].strip() if len(parts) > 5 else ""
            installed = True
        else:
            desc = parts[3].strip() if len(parts) > 3 else ""
            origin = parts[4].strip() if len(parts) > 4 else "flathub"
            installation = ""
            installed = False
        origin = (origin.split(",")[0].strip() or "flathub")
        if installation not in ("user", "system"):
            installation = "system" if kind == "list" else ""
        items.append(
            {
                "id": appid,
                "name": name or appid,
                "version": version,
                "desc": desc,
                "origin": origin,
                "installation": installation,
                "installed": installed,
            }
        )
    return items


def _flatpak_installed_map() -> dict[str, dict]:
    env = os.environ.copy()
    env["LANG"] = "C"
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.run(
            [
                _flatpak_bin(),
                "list",
                "--app",
                "--columns=application,name,version,origin,installation,description",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=20,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    items = _flatpak_parse_rows(proc.stdout or "", kind="list")
    return {str(item["id"]): item for item in items}


def _flatpak_search_one(term: str, limit: int) -> list[dict]:
    env = os.environ.copy()
    env["LANG"] = "C"
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.run(
            [
                _flatpak_bin(),
                "search",
                "--columns=application,name,version,description,remotes",
                term,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=25,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from exc
    return _flatpak_parse_rows(proc.stdout or "", kind="search")[:limit]


def _flatpak_search(query: str, limit: int = 80) -> list[dict]:
    installed = _flatpak_installed_map()
    query = (query or "").strip()
    if not query:
        return sorted(installed.values(), key=lambda item: str(item.get("name") or "").casefold())
    terms = _apt_search_terms(query)
    if not terms:
        return []
    merged: dict[str, dict] = {}
    per = max(40, limit)
    for term in terms:
        for item in _flatpak_search_one(term, per):
            appid = str(item.get("id") or "")
            if not appid:
                continue
            have = installed.get(appid)
            if have is not None:
                item["installed"] = True
                item["installation"] = have.get("installation") or item.get("installation")
                item["origin"] = have.get("origin") or item.get("origin")
            prev = merged.get(appid)
            if prev is None:
                merged[appid] = item
            elif item.get("installed"):
                prev["installed"] = True
    keys = [term.casefold() for term in terms]
    nterms = len(keys)

    def score(item: dict) -> tuple:
        import re

        appid = str(item.get("id") or "").casefold()
        name = str(item.get("name") or "").casefold()
        blob = f"{appid} {name} {item.get('desc') or ''}".casefold()

        def word(hay: str, key: str) -> bool:
            return bool(re.search(rf"(^|[^a-z0-9]){re.escape(key)}([^a-z0-9]|$)", hay))

        exact_name = any(key == name for key in keys)
        exact_id = any(key == appid or appid.endswith("." + key) for key in keys)
        name_words = sum(1 for key in keys if word(name, key))
        id_words = sum(1 for key in keys if word(appid.replace(".", " "), key) or key in appid)
        hits = sum(1 for key in keys if key in blob)
        return (exact_name, exact_id, name_words == nterms, name_words, id_words, hits)

    ranked = sorted(merged.values(), key=score, reverse=True)
    return ranked[:limit]


def _flatpak_apply(
    password: str | None,
    install: list[str],
    remove: list[str],
    origins: dict[str, str],
    installs_where: dict[str, str],
) -> None:
    def _line(text: str) -> None:
        _FLATPAK["log"] += text
        _flatpak_emit("log", text)

    bin_ = _flatpak_bin()
    ok_install: list[str] = []
    ok_remove: list[str] = []
    if install:
        from collections import defaultdict

        groups: dict[str, list[str]] = defaultdict(list)
        for appid in install:
            origin = origins.get(appid) or "flathub"
            groups[origin].append(appid)
        _line("$ flatpak remote-add --if-not-exists flathub …\n")
        _run_logged(
            [
                bin_,
                "remote-add",
                "--if-not-exists",
                "flathub",
                "https://dl.flathub.org/repo/flathub.flatpakrepo",
            ],
            on_line=_line,
            password=password,
        )
        for origin, names in groups.items():
            shown = "sudo flatpak install -y --noninteractive --system " + origin + " " + " ".join(names)
            header = f"$ {shown}\n"
            _FLATPAK["log"] += header
            _flatpak_emit("log", header)
            argv = [
                bin_,
                "install",
                "-y",
                "--noninteractive",
                "--system",
                origin,
                *names,
            ]
            if _run_logged(argv, on_line=_line, password=password) == 0:
                ok_install.extend(names)
    if remove:
        from collections import defaultdict

        groups = defaultdict(list)
        for appid in remove:
            where = (installs_where.get(appid) or "system").casefold()
            groups["user" if where == "user" else "system"].append(appid)
        for where, names in groups.items():
            flag = "--user" if where == "user" else "--system"
            need_pass = password if where == "system" else None
            shown = (
                ("sudo " if need_pass else "")
                + "flatpak uninstall -y --noninteractive "
                + flag
                + " "
                + " ".join(names)
            )
            header = f"$ {shown}\n"
            _FLATPAK["log"] += header
            _flatpak_emit("log", header)
            argv = [bin_, "uninstall", "-y", "--noninteractive", flag, *names]
            if _run_logged(argv, on_line=_line, password=need_pass) == 0:
                ok_remove.extend(names)

    _FLATPAK["running"] = False
    _FLATPAK["done_install"] = ok_install
    _FLATPAK["done_remove"] = ok_remove
    failed = (bool(install) and set(ok_install) != set(install)) or (
        bool(remove) and set(ok_remove) != set(remove)
    )
    if not failed:
        if install and remove:
            title = "Finished"
            body = _names_line("Installed", ok_install) + " " + _names_line("Uninstalled", ok_remove)
        elif remove:
            title = "Uninstall finished"
            body = _names_line("Uninstalled", ok_remove)
        else:
            title = "Install finished"
            body = _names_line("Installed", ok_install)
    else:
        title = "Some Flatpaks failed"
        body = "Check the log for details."
    _finish_job(_FLATPAK, _flatpak_emit, title=title, body=body, ok=not failed)


def flatpak_page() -> Gtk.Widget:
    box = _page()
    box.pack_start(
        _note("Search Flathub. Tick apps to install, untick installed apps to uninstall."),
        False,
        False,
        0,
    )
    query = Gtk.Entry()
    query.set_placeholder_text("steam")
    query.get_style_context().add_class("hyprcore-entry")
    search_btn = _button("Search")
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    query.set_hexpand(True)
    row.pack_start(query, True, True, 0)
    row.pack_start(search_btn, False, False, 0)
    box.pack_start(row, False, False, 0)

    box.pack_start(_section("Flatpaks"), False, False, 0)
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.NONE)
    lst.set_activate_on_single_click(True)
    lst.get_style_context().add_class("hyprcore-list")
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("hyprcore-list-frame")
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    scroll.set_size_request(-1, 220)
    scroll.add(lst)
    box.pack_start(scroll, True, True, 0)

    picked = Gtk.Label(label="No apps selected.", xalign=0.0)
    picked.get_style_context().add_class("hyprcore-subtitle")
    install = _button("Install selected")
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    actions.pack_start(install, False, False, 0)
    actions.pack_start(picked, True, True, 0)
    status = _note(_FLATPAK["status"])
    foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    foot.pack_start(actions, False, False, 0)
    foot.pack_start(status, False, False, 0)
    card = getattr(box, "_card", None)
    if card is not None:
        Gtk.Box.pack_end(card, foot, False, False, 0)
    else:
        box.pack_start(foot, False, False, 0)

    buf = Gtk.TextBuffer()
    if _FLATPAK["log"]:
        buf.set_text(_FLATPAK["log"])
    view = Gtk.TextView.new_with_buffer(buf)
    view.set_editable(False)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.get_style_context().add_class("hyprcore-text")
    log_scroll = Gtk.ScrolledWindow()
    log_scroll.get_style_context().add_class("hyprcore-well")
    log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    log_scroll.set_size_request(-1, 140)
    log_scroll.add(view)
    _clear_log(log_scroll, view)
    log_btn = _button("Log  ▸")
    log_reveal = Gtk.Revealer()
    log_reveal.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    log_reveal.set_reveal_child(False)
    log_reveal.add(log_scroll)
    box.pack_end(log_btn, False, False, 0)
    box.pack_end(log_reveal, False, False, 0)

    def _set_log(open_: bool) -> None:
        log_reveal.set_reveal_child(open_)
        log_btn.set_label("Log  ▾" if open_ else "Log  ▸")

    log_btn.connect("clicked", lambda *_a: _set_log(not log_reveal.get_reveal_child()))

    state = {"gen": 0, "rows": [], "ignore_toggle": False}
    sink = {
        "buf": buf,
        "view": view,
        "status": status,
        "install": install,
        "search_btn": search_btn,
        "open_log": lambda: _set_log(True),
    }
    _FLATPAK["sink"] = sink
    if _FLATPAK["running"]:
        install.set_sensitive(False)
        search_btn.set_sensitive(False)
        _set_log(True)

    def _drop(*_a) -> None:
        if _FLATPAK.get("sink") is sink:
            _FLATPAK["sink"] = None

    box.connect("destroy", _drop)

    def _to_install() -> list[str]:
        names = []
        for item in state["rows"]:
            check = getattr(item, "_check", None)
            name = str(getattr(item, "_pkg", "") or "")
            if check is None or getattr(item, "_installed", False):
                continue
            if check.get_active() and _valid_flatpak_id(name):
                names.append(name)
        return names

    def _to_remove() -> list[str]:
        names = []
        for item in state["rows"]:
            check = getattr(item, "_check", None)
            name = str(getattr(item, "_pkg", "") or "")
            if check is None or not getattr(item, "_installed", False):
                continue
            if (not check.get_active()) and _valid_flatpak_id(name):
                names.append(name)
        return names

    def _refresh_picked(*_a) -> None:
        if state.get("ignore_toggle"):
            return
        ins = _to_install()
        rem = _to_remove()
        if not ins and not rem:
            picked.set_text("No apps selected.")
            install.set_label("Install selected")
        elif ins and rem:
            picked.set_text(f"Install {len(ins)}, uninstall {len(rem)}")
            install.set_label("Apply selected")
        elif rem:
            if len(rem) == 1:
                picked.set_text("Uninstall " + rem[0])
            else:
                picked.set_text(
                    f"{len(rem)} apps: " + ", ".join(rem[:8]) + ("…" if len(rem) > 8 else "")
                )
            install.set_label("Uninstall selected")
        elif len(ins) == 1:
            picked.set_text(ins[0])
            install.set_label("Install selected")
        else:
            picked.set_text(
                f"{len(ins)} apps: " + ", ".join(ins[:8]) + ("…" if len(ins) > 8 else "")
            )
            install.set_label("Install selected")

    def _clear_rows() -> None:
        for child in list(lst.get_children()):
            lst.remove(child)
            child.destroy()
        state["rows"] = []
        _refresh_picked()

    def _add_row(item: dict) -> None:
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("hyprcore-list-row")
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        check = Gtk.CheckButton()
        check.set_valign(Gtk.Align.CENTER)
        installed = bool(item.get("installed"))
        check.set_active(installed)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title = Gtk.Label(label=str(item.get("name") or item.get("id") or ""), xalign=0.0)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.get_style_context().add_class("hyprcore-row-title")
        appid = str(item.get("id") or "")
        base_desc = str(item.get("desc") or "").strip()
        version = str(item.get("version") or "").strip()
        bits = []
        if installed:
            bits.append("Installed")
        if version:
            bits.append(version)
        if appid:
            bits.append(appid)
        extra = "  ·  ".join(bits)
        if base_desc:
            extra = extra + ("  ·  " if extra else "") + base_desc
        desc = Gtk.Label(label=extra, xalign=0.0)
        desc.set_ellipsize(Pango.EllipsizeMode.END)
        desc.get_style_context().add_class("hyprcore-row-desc")
        text.pack_start(title, False, False, 0)
        text.pack_start(desc, False, False, 0)
        inner.pack_start(check, False, False, 0)
        inner.pack_start(text, True, True, 0)
        if installed:
            badge = Gtk.Label(label="Installed")
            badge.get_style_context().add_class("hyprcore-badge")
            badge.set_valign(Gtk.Align.CENTER)
            inner.pack_end(badge, False, False, 0)
        row.add(inner)
        row._pkg = appid  # type: ignore[attr-defined]
        row._check = check  # type: ignore[attr-defined]
        row._installed = installed  # type: ignore[attr-defined]
        row._origin = str(item.get("origin") or "flathub")  # type: ignore[attr-defined]
        row._installation = str(item.get("installation") or "")  # type: ignore[attr-defined]
        row._base_desc = base_desc  # type: ignore[attr-defined]
        row._version = version  # type: ignore[attr-defined]
        row._pretty = str(item.get("name") or appid)  # type: ignore[attr-defined]
        row._desc = desc  # type: ignore[attr-defined]
        check.connect("toggled", _refresh_picked)
        lst.add(row)
        state["rows"].append(row)

    def _fill(items: list[dict], err: str) -> None:
        _clear_rows()
        if err:
            status.set_text(err)
            return
        if not items:
            status.set_text("No Flatpaks matched.")
            return
        for item in items:
            _add_row(item)
        lst.show_all()
        status.set_text(f"{len(items)} app{'s' if len(items) != 1 else ''}.")
        _refresh_picked()

    def _search(*_a) -> None:
        if _FLATPAK["running"]:
            return
        needle = query.get_text().strip()
        state["gen"] += 1
        gen = state["gen"]
        status.set_text("Searching…" if needle else "Loading installed Flatpaks…")
        search_btn.set_sensitive(False)

        def _work() -> None:
            try:
                items = _flatpak_search(needle)
                err = ""
            except Exception as exc:
                items = []
                err = str(exc) or "Search failed."

            def _done() -> bool:
                if state["gen"] != gen:
                    return False
                search_btn.set_sensitive(True)
                _fill(items, err)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_work, daemon=True).start()

    def _set_row_installed(row, installed: bool) -> None:
        row._installed = installed  # type: ignore[attr-defined]
        check = getattr(row, "_check", None)
        desc = getattr(row, "_desc", None)
        base = str(getattr(row, "_base_desc", "") or "")
        version = str(getattr(row, "_version", "") or "")
        appid = str(getattr(row, "_pkg", "") or "")
        state["ignore_toggle"] = True
        if check is not None:
            check.set_active(installed)
        state["ignore_toggle"] = False
        bits = []
        if installed:
            bits.append("Installed")
            row._installation = "system"  # type: ignore[attr-defined]
        if version:
            bits.append(version)
        if appid:
            bits.append(appid)
        extra = "  ·  ".join(bits)
        if base:
            extra = extra + ("  ·  " if extra else "") + base
        if desc is not None:
            desc.set_text(extra)

    def _sync_rows() -> None:
        done_install = set(_FLATPAK.get("done_install") or [])
        done_remove = set(_FLATPAK.get("done_remove") or [])
        if not done_install and not done_remove:
            _refresh_picked()
            return
        for item in state["rows"]:
            name = str(getattr(item, "_pkg", "") or "")
            if name in done_install:
                _set_row_installed(item, True)
            elif name in done_remove:
                _set_row_installed(item, False)
        _FLATPAK["done_install"] = []
        _FLATPAK["done_remove"] = []
        _refresh_picked()

    sink["sync_rows"] = _sync_rows

    def _toggle(_lb, row) -> None:
        if _FLATPAK["running"]:
            return
        check = getattr(row, "_check", None)
        if check is not None:
            check.set_active(not check.get_active())

    def _install(*_a) -> None:
        if _FLATPAK["running"]:
            return
        names = _to_install()
        remove = _to_remove()
        if not names and not remove:
            status.set_text("Tick apps to install, or untick installed ones to uninstall.")
            return
        origins = {}
        where = {}
        for item in state["rows"]:
            appid = str(getattr(item, "_pkg", "") or "")
            if appid in names:
                origins[appid] = str(getattr(item, "_origin", "") or "flathub")
            if appid in remove:
                where[appid] = str(getattr(item, "_installation", "") or "system")
        need_sudo = bool(names) or any((where.get(appid) or "system") != "user" for appid in remove)
        if names and remove:
            prompt = (
                f"Enter your sudo password to install {len(names)} and "
                f"uninstall {len(remove)} Flatpak{'s' if (len(names) + len(remove)) != 1 else ''}."
            )
            confirm = "Apply"
            busy = "Applying…"
        elif remove:
            prompt = (
                f"Enter your sudo password to uninstall {len(remove)} "
                f"Flatpak{'s' if len(remove) != 1 else ''}."
            )
            confirm = "Uninstall"
            busy = "Uninstalling…"
        else:
            prompt = (
                f"Enter your sudo password to install {len(names)} "
                f"Flatpak{'s' if len(names) != 1 else ''}."
            )
            confirm = "Install"
            busy = "Installing…"
        password = None
        if need_sudo:
            password = _ask_sudo_password(prompt, confirm)
            if not password:
                return
        _FLATPAK["running"] = True
        _FLATPAK["log"] = ""
        _FLATPAK["status"] = busy
        _FLATPAK["done_install"] = []
        _FLATPAK["done_remove"] = []
        buf.set_text("")
        status.set_text(_FLATPAK["status"])
        search_btn.set_sensitive(False)
        install.set_sensitive(False)
        _set_log(True)
        threading.Thread(
            target=_flatpak_apply,
            args=(password, names, remove, origins, where),
            daemon=True,
        ).start()

    lst.connect("row-activated", _toggle)
    search_btn.connect("clicked", _search)
    query.connect("activate", _search)
    install.connect("clicked", _install)
    GLib.idle_add(lambda: (_search(), False)[1])
    return box


def about_page() -> Gtk.Widget:
    box = _page()
    box.pack_start(
        _note(
            "Settings for this desktop. Wi-Fi, displays, sound, Bluetooth, "
            "themes, and configs open here from the Waybar."
        ),
        False,
        False,
        0,
    )
    author = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    author_name = Gtk.Label(label="Author", xalign=0.0)
    author_name.set_width_chars(12)
    author_name.get_style_context().add_class("hyprcore-row-title")
    author.pack_start(author_name, False, False, 0)
    author.pack_start(_note("Kevin Hinds"), True, True, 0)
    box.pack_start(author, False, False, 0)

    repo = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    repo_name = Gtk.Label(label="Repository", xalign=0.0)
    repo_name.set_width_chars(12)
    repo_name.get_style_context().add_class("hyprcore-row-title")
    link = Gtk.Label(xalign=0.0)
    link.set_markup(
        '<a href="https://github.com/khinds10-hyprCore/hyprCore">github.com/khinds10-hyprCore/hyprCore</a>'
    )
    link.get_style_context().add_class("hyprcore-subtitle")
    repo.pack_start(repo_name, False, False, 0)
    repo.pack_start(link, True, True, 0)
    box.pack_start(repo, False, False, 0)
    return box
