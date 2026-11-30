#!/bin/sh
# Waybar clock — format comes from hyprCore Date & Time settings.
export PYTHONPATH="${HOME}/.local/share/hyprcore:${HOME}/configs/hyprcore:/usr/share/hyprcore${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m hyprcore_clock_format
