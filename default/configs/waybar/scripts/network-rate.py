#!/usr/bin/env python3
"""Waybar network icon + ↓/↑ rates with a fixed-width label (no bar jump)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

STATE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "hyprcore-waybar-net-rate.json"
SKIP = {"lo", "docker0", "virbr0", "br-"}
# Prefer the waybar config dir (often ~/configs/waybar via ~/.config/waybar).
_WAYBAR_DIR = Path(__file__).resolve().parent.parent
_MODULES = _WAYBAR_DIR / "modules.toml"
_LEGACY = _WAYBAR_DIR / "network.toml"


def _toml_bool(path: Path, key: str) -> bool | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    key_l = key.lower()
    for line in text.splitlines():
        s = line.split("#", 1)[0].strip()
        if "=" not in s:
            continue
        k, _, v = s.partition("=")
        if k.strip().lower() != key_l:
            continue
        return v.strip().lower() in ("1", "true", "yes", "on")
    return None


def _show_rates() -> bool:
    # modules.toml (gtk-configs) wins; fall back to legacy network.toml.
    for path, key in ((_MODULES, "network_show_value"), (_LEGACY, "show_rates")):
        val = _toml_bool(path, key)
        if val is not None:
            return val
    return True


def _read_dev() -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    try:
        lines = Path("/proc/net/dev").read_text(encoding="utf-8").splitlines()[2:]
    except OSError:
        return out
    for line in lines:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        iface = name.strip()
        if not iface or iface in SKIP or iface.startswith(("veth", "br-", "docker", "tun", "tap", "wg")):
            continue
        cols = rest.split()
        if len(cols) < 9:
            continue
        # rx_bytes, ..., tx_bytes
        out[iface] = (int(cols[0]), int(cols[8]))
    return out


def _nm_info() -> tuple[str, str, str]:
    """Return (kind, ifname, tooltip) where kind is wifi|ethernet|down."""
    try:
        proc = subprocess.run(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "down", "", "Disconnected"
    wifi = eth = None
    for line in (proc.stdout or "").splitlines():
        parts = line.split(":")
        if len(parts) < 4:
            continue
        dev, typ, state, conn = parts[0], parts[1], parts[2], ":".join(parts[3:])
        if state != "connected":
            continue
        if typ == "wifi" and wifi is None:
            wifi = (dev, conn or dev)
        elif typ == "ethernet" and eth is None:
            eth = (dev, conn or dev)
    if wifi:
        essid = wifi[1]
        strength = ""
        try:
            s = subprocess.run(
                ["nmcli", "-t", "-f", "IN-USE,SIGNAL", "device", "wifi", "list", "ifname", wifi[0]],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            for row in (s.stdout or "").splitlines():
                if row.startswith("*:") or row.startswith("*:"):
                    strength = row.split(":")[-1]
                    break
                if row.startswith("*"):
                    strength = row.split(":")[-1] if ":" in row else ""
                    break
        except (OSError, subprocess.TimeoutExpired):
            pass
        tip = f"{essid}" + (f" {strength}%" if strength.isdigit() else "")
        return "wifi", wifi[0], tip
    if eth:
        return "ethernet", eth[0], eth[1]
    return "down", "", "Disconnected"


def _fmt_rate(bps: float) -> str:
    n = max(0.0, bps)
    if n < 1024:
        return f"{n:5.0f}B"
    if n < 1024**2:
        return f"{n / 1024:5.1f}K"
    if n < 1024**3:
        return f"{n / (1024**2):5.1f}M"
    return f"{n / (1024**3):5.1f}G"


def main() -> None:
    kind, ifname, tip = _nm_info()
    now = time.time()
    counters = _read_dev()

    prev: dict = {}
    try:
        prev = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        prev = {}

    STATE.write_text(
        json.dumps({"t": now, "counters": {k: list(v) for k, v in counters.items()}}),
        encoding="utf-8",
    )

    down = up = 0.0
    if kind != "down" and ifname:
        rx, tx = counters.get(ifname, (0, 0))
        old = (prev.get("counters") or {}).get(ifname)
        dt = max(0.2, now - float(prev.get("t") or now))
        if old and len(old) == 2:
            down = max(0.0, (rx - int(old[0])) / dt)
            up = max(0.0, (tx - int(old[1])) / dt)

    if kind == "wifi":
        icon = "\uf1eb"
        css = "wifi"
    elif kind == "ethernet":
        icon = "\uf1e6"
        css = "ethernet"
    else:
        icon = "\uf071"
        css = "disconnected"

    rates = _show_rates()
    if not rates:
        text = icon
        tooltip = tip if kind == "down" else (
            f"{tip}\n↓ {_fmt_rate(down).strip()}  ↑ {_fmt_rate(up).strip()}"
        )
        css = f"{css} rates-off"
    elif kind == "down":
        # Fixed glyph budget: icon + rates
        text = f"{icon}   ----↓  ----↑"
        tooltip = tip
    else:
        text = f"{icon} {_fmt_rate(down)}↓ {_fmt_rate(up)}↑"
        tooltip = f"{tip}\n↓ {_fmt_rate(down).strip()}  ↑ {_fmt_rate(up).strip()}"

    print(
        json.dumps(
            {
                "text": text,
                "tooltip": tooltip,
                "class": css,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
