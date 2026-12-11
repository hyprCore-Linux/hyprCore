"""Best-effort session reload after saving configs."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def _run(cmd: list[str], *, timeout: int = 8) -> tuple[bool, str]:
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=os.environ.copy(),
        )
        if r.returncode == 0:
            return True, (r.stdout or "").strip()
        return False, (r.stderr or r.stdout or f"exit {r.returncode}").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def reload_hypr() -> tuple[bool, str]:
    if not shutil.which("hyprctl"):
        return False, "hyprctl not found"
    return _run(["hyprctl", "reload"])


def reload_waybar() -> tuple[bool, str]:
    # SIGUSR2 = reload styles/config for waybar (colors / CSS).
    if shutil.which("killall"):
        ok, msg = _run(["killall", "-SIGUSR2", "waybar"])
        if ok:
            return True, "waybar SIGUSR2"
        return False, msg or "waybar not running"
    return False, "killall not found"


def restart_waybar() -> tuple[bool, str]:
    """Full restart so modules-right changes from modules.toml take effect."""
    home = Path.home()
    launch = home / ".config" / "waybar" / "scripts" / "launch.sh"
    if not launch.is_file():
        launch = home / "configs" / "waybar" / "scripts" / "launch.sh"
    if not launch.is_file():
        return False, "launch.sh not found"
    # Apply prefs into config, then replace the running bar.
    apply = launch.parent / "apply-modules.py"
    if apply.is_file():
        conf = launch.parent.parent / "config"
        _run(["python3", str(apply), str(conf)], timeout=5)
    if shutil.which("killall"):
        _run(["killall", "waybar"])
    # Detach relaunch
    try:
        subprocess.Popen(
            ["bash", str(launch)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=os.environ.copy(),
        )
        return True, "waybar restarted"
    except OSError as e:
        return False, str(e)


def reload_mako() -> tuple[bool, str]:
    if shutil.which("makoctl"):
        return _run(["makoctl", "reload"])
    if shutil.which("killall"):
        return _run(["killall", "-SIGUSR2", "mako"])
    return False, "makoctl/killall not found"


def apply_for_files(rels: list[str]) -> list[str]:
    """Reload components affected by saved relative paths. Return status lines."""
    notes: list[str] = []
    joined = " ".join(rels)
    if any(r.startswith("hypr/") for r in rels):
        ok, msg = reload_hypr()
        notes.append(f"hypr: {'ok' if ok else 'skip'} ({msg})")
    waybar_rels = [r for r in rels if r.startswith("waybar/")]
    if waybar_rels:
        # Module list / battery format need a full restart; CSS-only can SIGUSR2.
        needs_restart = any(
            r in ("waybar/modules.toml", "waybar/config", "waybar/network.toml")
            or r.endswith("modules.toml")
            for r in waybar_rels
        )
        if needs_restart:
            ok, msg = restart_waybar()
            notes.append(f"waybar: {'ok' if ok else 'skip'} ({msg})")
        else:
            ok, msg = reload_waybar()
            notes.append(f"waybar: {'ok' if ok else 'skip'} ({msg})")
    if any(r.startswith("mako/") for r in rels):
        ok, msg = reload_mako()
        notes.append(f"mako: {'ok' if ok else 'skip'} ({msg})")
    if "fuzzel/fuzzel.ini" in rels:
        notes.append("fuzzel: restart launcher to pick up changes")
    if not notes and joined:
        notes.append("saved (no session reload needed)")
    return notes
