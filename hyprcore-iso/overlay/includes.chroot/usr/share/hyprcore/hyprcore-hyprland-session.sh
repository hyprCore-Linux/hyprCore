#!/bin/sh
# LightDM / greetd entry: start Hyprland with hyprCore session environment.

set -e

if [ -r /usr/share/hyprcore/hyprcore-hyprland-session-env.sh ]; then
	# shellcheck source=/usr/share/hyprcore/hyprcore-hyprland-session-env.sh
	. /usr/share/hyprcore/hyprcore-hyprland-session-env.sh
	hyprcore_hyprland_session_env
fi

# Clear failed portal units left by the previous graphical session (user systemd
# often survives logout). They must not start until Hyprland owns WAYLAND_DISPLAY.
if command -v systemctl >/dev/null 2>&1; then
	systemctl --user stop \
		xdg-desktop-portal-hyprland.service \
		xdg-desktop-portal-gtk.service \
		xdg-desktop-portal.service \
		2>/dev/null || true
	systemctl --user reset-failed \
		xdg-desktop-portal-hyprland.service \
		xdg-desktop-portal-gtk.service \
		xdg-desktop-portal.service \
		2>/dev/null || true
fi

# Live media may ship a personalize monitor layout with named outputs.
# That modeset runs before exec-once, so a machine whose panel is not
# those outputs stays black and Calamares never appears. Use the default
# preferred-mode layout for this boot only. /etc/skel still has the
# installed-system file.
if grep -qw boot=live /proc/cmdline 2>/dev/null; then
	_hypr_conf="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"
	if [ -d "$_hypr_conf" ] && [ -w "$_hypr_conf" ]; then
		cat >"$_hypr_conf/monitors.lua" <<'EOF'
-- Live session. Each connected display uses its preferred mode.
-- The installed-system layout stays in /etc/skel.
hl.monitor({
    output = "",
    mode = "preferred",
    position = "auto",
    scale = "1",
})
EOF
	fi
fi

# gtk-theme rewrites border/rounding lines on login. If that drops the comma
# before the next field, Hyprland cannot parse the config on the next boot.
if [ -x /usr/local/bin/hyprcore-repair-hypr-lua ]; then
	/usr/local/bin/hyprcore-repair-hypr-lua
elif [ -x "${HOME:-}/.local/bin/hyprcore-repair-hypr-lua" ]; then
	"${HOME:-}/.local/bin/hyprcore-repair-hypr-lua"
fi

exec start-hyprland
