#!/bin/sh
# Start Waybar on every connected output. A personalize overlay may pin
# "output" in config when a machine needs a single bar.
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

exec waybar -c "$conf" -s "$style"
