#!/bin/sh
# Waybar is pinned to HDMI-A-1 in config for the workstation. On a laptop
# with that output unplugged, Waybar starts and then has no bar. Use HDMI
# when it is connected; otherwise show the bar on every connected screen.
set -eu

conf="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/config"
style="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/style.css"
scripts="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
	HYPRLAND_INSTANCE_SIGNATURE="$(ls "$XDG_RUNTIME_DIR/hypr" 2>/dev/null | head -1 || true)"
	export HYPRLAND_INSTANCE_SIGNATURE
fi

# Apply module visibility / show-value prefs into config before start.
if [ -x "$scripts/apply-modules.py" ] || [ -f "$scripts/apply-modules.py" ]; then
	python3 "$scripts/apply-modules.py" "$conf" || true
fi

if hyprctl monitors -j 2>/dev/null | grep -q '"name": "HDMI-A-1"'; then
	exec waybar -c "$conf" -s "$style"
fi

tmp="$(mktemp /tmp/waybar-config.XXXXXX.json)"
python3 - "$conf" "$tmp" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
with open(src, encoding="utf-8") as fh:
    cfg = json.load(fh)
cfg.pop("output", None)
with open(dst, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh)
PY
exec waybar -c "$tmp" -s "$style"
