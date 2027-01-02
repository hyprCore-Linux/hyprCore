#!/usr/bin/env python3
"""Rebuild waybar/config modules-right (and battery formats) from modules.toml."""

from __future__ import annotations

import json
import sys
from pathlib import Path

WAYBAR = Path(__file__).resolve().parent.parent
CONFIG = WAYBAR / "config"
PREFS = WAYBAR / "modules.toml"

DEFAULTS: dict[str, bool] = {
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


def _weather_has_key() -> bool:
    path = Path.home() / ".config" / "hyprcore" / "weather.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    return bool(str(data.get("api_key") or "").strip())


def _load_prefs() -> dict[str, bool]:
    prefs = dict(DEFAULTS)
    try:
        text = PREFS.read_text(encoding="utf-8")
    except OSError:
        return prefs
    for line in text.splitlines():
        s = line.split("#", 1)[0].strip()
        if "=" not in s:
            continue
        k, _, v = s.partition("=")
        key = k.strip()
        if key not in prefs:
            continue
        prefs[key] = v.strip().lower() in ("1", "true", "yes", "on")
    return prefs


def _build_modules_right(p: dict[str, bool]) -> list[str]:
    right: list[str] = []
    if p["show_clock"]:
        right.append("custom/clock")
    if p["show_weather"] and _weather_has_key():
        right.append("custom/weather")
    if p["show_gtk_sync"]:
        right.append("custom/gtk-sync")
    if p["show_volume"]:
        right.append("image#volume")
        if p["volume_show_value"]:
            right.append("custom/volume-value")
    if p["show_cpu"]:
        right.append("image#cpu")
        if p["cpu_show_value"]:
            right.append("custom/cpu-value")
    if p["show_memory"]:
        right.append("image#memory")
        if p["memory_show_value"]:
            right.append("custom/memory-value")
    if p["show_network"]:
        right.append("custom/network")
    right.append("tray")
    right.append("custom/settings")
    if p["show_battery"]:
        right.append("battery")
    if p["show_power"]:
        right.append("custom/power")
    return right


def _patch_battery(cfg: dict, show_value: bool) -> None:
    bat = cfg.setdefault("battery", {})
    if show_value:
        bat["format"] = "{icon} {capacity}%"
        bat["format-charging"] = "{icon} {capacity}% \uf0e7"
        bat["format-plugged"] = "{icon} {capacity}%"
    else:
        bat["format"] = "{icon}"
        bat["format-charging"] = "{icon} \uf0e7"
        bat["format-plugged"] = "{icon}"


def apply(config_path: Path | None = None) -> int:
    path = config_path or CONFIG
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"apply-modules: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    prefs = _load_prefs()
    cfg["modules-right"] = _build_modules_right(prefs)
    _patch_battery(cfg, prefs["battery_show_value"])
    # Ensure value module blocks exist (definitions live in config).
    for kind in ("cpu", "memory", "volume"):
        key = f"custom/{kind}-value"
        cfg.setdefault(
            key,
            {
                "exec": f"$HOME/.config/waybar/scripts/stat-value.sh {kind}",
                "return-type": "json",
                "interval": 1,
                "format": "{}",
                "tooltip": True,
            },
        )
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    raise SystemExit(apply(target))
