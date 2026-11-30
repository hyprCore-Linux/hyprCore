"""Shared Waybar clock formatting for hyprCore Date & Time settings."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

PREF = Path.home() / ".config" / "hyprcore" / "clock.json"

# Tokens: weekday, weekday_full, month, month_full, month_num, day, day_ord,
# year, time (respects 12/24), time_12, time_24
# (id, short label, pattern)
PRESETS: list[tuple[str, str, str]] = [
    (
        "weekday_short_mdy_time",
        "Weekday · month day · time",
        "{weekday} {month} {day_ord} {time}",
    ),
    (
        "time_weekday_mdy",
        "Time · weekday · month day",
        "{time} {weekday} {month} {day_ord}",
    ),
    (
        "weekday_full_mdy_time",
        "Full weekday · full month",
        "{weekday_full}, {month_full} {day_ord} {time}",
    ),
    (
        "mdy_comma_time",
        "Month day, year · time",
        "{month} {day}, {year} {time}",
    ),
    (
        "ymd_time",
        "ISO date · time",
        "{year}-{month_num:02d}-{day:02d} {time}",
    ),
    (
        "slash_mdy_time",
        "Numeric date · time",
        "{month_num}/{day}/{year} {time}",
    ),
    (
        "weekday_time",
        "Weekday · time",
        "{weekday} {time}",
    ),
    (
        "time_only",
        "Time only",
        "{time}",
    ),
]

DEFAULT_PRESET = "weekday_short_mdy_time"
_PRESET_IDS = {p[0] for p in PRESETS}
_PRESET_PATTERNS = {p[0]: p[2] for p in PRESETS}


def _ordinal(day: int) -> str:
    if 11 <= day <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def read_prefs() -> dict[str, Any]:
    hour12 = True
    preset = DEFAULT_PRESET
    # Legacy single-line clock-format file
    legacy = Path.home() / ".config" / "hyprcore" / "clock-format"
    if legacy.is_file():
        try:
            mode = legacy.read_text(encoding="utf-8").strip()
            hour12 = mode != "24"
        except OSError:
            pass
    if PREF.is_file():
        try:
            data = json.loads(PREF.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        if isinstance(data, dict):
            if "hour12" in data:
                hour12 = bool(data["hour12"])
            elif str(data.get("hour_cycle", "")).strip() == "24":
                hour12 = False
            elif str(data.get("hour_cycle", "")).strip() == "12":
                hour12 = True
            raw_preset = str(data.get("preset") or "").strip()
            if raw_preset in _PRESET_IDS:
                preset = raw_preset
    return {"hour12": hour12, "preset": preset}


def write_prefs(*, hour12: bool | None = None, preset: str | None = None) -> dict[str, Any]:
    prefs = read_prefs()
    if hour12 is not None:
        prefs["hour12"] = bool(hour12)
    if preset is not None and preset in _PRESET_IDS:
        prefs["preset"] = preset
    PREF.parent.mkdir(parents=True, exist_ok=True)
    tmp = PREF.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(prefs, indent=2) + "\n", encoding="utf-8")
    tmp.replace(PREF)
    # Keep legacy file in sync for older helpers
    legacy = Path.home() / ".config" / "hyprcore" / "clock-format"
    try:
        legacy.write_text(("12" if prefs["hour12"] else "24") + "\n", encoding="utf-8")
    except OSError:
        pass
    return prefs


def format_now(when: datetime | None = None, *, hour12: bool | None = None, preset: str | None = None) -> str:
    prefs = read_prefs()
    use_12 = prefs["hour12"] if hour12 is None else bool(hour12)
    style = prefs["preset"] if preset is None else preset
    if style not in _PRESET_PATTERNS:
        style = DEFAULT_PRESET
    now = when or datetime.now()
    day = now.day
    # Keep leading zero on hour (01:11 PM / 10:57 AM)
    time_12 = now.strftime("%I:%M %p")
    time_24 = now.strftime("%H:%M")
    tokens = {
        "weekday": now.strftime("%a"),
        "weekday_full": now.strftime("%A"),
        "month": now.strftime("%b"),
        "month_full": now.strftime("%B"),
        "month_num": now.month,
        "day": day,
        "day_ord": f"{day}{_ordinal(day)}",
        "year": now.year,
        "time_12": time_12,
        "time_24": time_24,
        "time": time_12 if use_12 else time_24,
    }
    try:
        return _PRESET_PATTERNS[style].format(**tokens)
    except (KeyError, ValueError):
        return _PRESET_PATTERNS[DEFAULT_PRESET].format(**tokens)


def preview(preset: str, *, hour12: bool | None = None) -> str:
    return format_now(hour12=hour12, preset=preset)


def reload_waybar() -> None:
    import subprocess

    subprocess.run(
        ["pkill", "-USR2", "-x", "waybar"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main() -> int:
    print(format_now())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
