#!/usr/bin/env bash
# Calamares Server profile: purge slim-live GUI + Hyprland runtime, boot to console + SSH.
# Also strip desktop skel/home configs, XDG Desktop/Documents/… folders, and gtk-apps.
set -euo pipefail

PURGE_LIST="${HYPRCORE_LIVE_PURGE_LIST:-/etc/calamares/hyprcore-live-purge.list}"

# Hook 997 installs these into the squashfs outside install-list # --- live ---,
# so they are not always present in the generated purge list. Always include them.
HYPRLAND_RUNTIME=(
	hyprland
	hyprland-guiutils
	hyprpaper
	hyprpicker
	hyprlock
	xdg-desktop-portal-hyprland
	ydotool
)
# ydotool is Desktop-only (Active-User mouse jiggler). Purge it on Server.

# Desktop-oriented paths under configs/ (~/configs) and matching ~/.config links.
DESKTOP_CONFIG_NAMES=(
	hypr
	waybar
	gtk-3.0
	gtk-4.0
	gtk-apps
	file-templates
	mimeapps.list
	xdg-terminals.list
	gnome-xdg-terminals.list
)

echo "[hyprcore-server] Applying Server profile (console + SSH)…"

_collect_installed() {
	local -n _out=$1
	shift
	local pkg
	for pkg in "$@"; do
		[[ -n "$pkg" ]] || continue
		if dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q ' install ok installed'; then
			_out+=("$pkg")
		fi
	done
}

_to_purge=()

if [[ -r "$PURGE_LIST" ]]; then
	mapfile -t _pkgs < <(awk '
		/^[[:space:]]*#/ { next }
		/^[[:space:]]*$/ { next }
		{ print $1 }
	' "$PURGE_LIST")
	_collect_installed _to_purge "${_pkgs[@]}"
else
	echo "[hyprcore-server] WARNING: missing $PURGE_LIST — continuing with Hyprland runtime purge only." >&2
fi

_collect_installed _to_purge "${HYPRLAND_RUNTIME[@]}"

# Deduplicate while preserving order
if ((${#_to_purge[@]} > 0)); then
	mapfile -t _to_purge < <(printf '%s\n' "${_to_purge[@]}" | awk 'NF && !seen[$0]++')
fi

if ((${#_to_purge[@]} > 0)); then
	echo "[hyprcore-server] Purging ${#_to_purge[@]} GUI / Hyprland packages…"
	export DEBIAN_FRONTEND=noninteractive
	apt-get purge -y "${_to_purge[@]}" || apt-get purge -y --allow-remove-essential "${_to_purge[@]}" || true
	apt-get autoremove -y --purge || true
else
	echo "[hyprcore-server] No GUI packages to purge."
fi

rm -f /etc/lightdm/lightdm.conf.d/50-hyprcore-live-autologin.conf \
	/etc/lightdm/lightdm.conf.d/98-hyprcore-autologin.conf \
	/etc/lightdm/lightdm.conf.d/88-hyprcore-hyprland-session.conf \
	/etc/lightdm/lightdm.conf.d/10-hyprcore-lightdm-debug.conf 2>/dev/null || true

# Desktop-only services. Keep hostreporter, powersaver, and CPU TDP.
rm -rf /usr/local/lib/hyprcore/services/screensaver \
	/usr/local/lib/hyprcore/services/gtksync \
	/usr/local/lib/hyprcore/services/remux \
	/usr/local/lib/hyprcore/services/activeuser \
	/usr/local/lib/hyprcore/services/ydotoolremote \
	/usr/local/lib/hyprcore/services/usbinput \
	/usr/local/lib/hyprcore/services/hyprspace 2>/dev/null || true
rm -f /etc/systemd/system/remux.service \
	/etc/systemd/system/multi-user.target.wants/remux.service \
	/etc/systemd/system/reset-usb-keyboards.service \
	/etc/systemd/system/multi-user.target.wants/reset-usb-keyboards.service \
	/etc/sudoers.d/usb-input-reattach \
	/usr/local/sbin/usb-input-reattach \
	/usr/local/sbin/reset-usb-keyboards \
	/usr/local/bin/hyprcore-ensure-hyprspace \
	/usr/local/bin/hyprcore-fix-hyprspace-now 2>/dev/null || true
if command -v systemctl >/dev/null 2>&1; then
	systemctl disable --now remux.service reset-usb-keyboards.service 2>/dev/null || true
fi

# Remove staged Desktop session / gtk-apps helpers (not apt packages).
rm -rf /usr/local/lib/hyprcore/gtk-apps \
	/usr/share/hyprcore/gtk-apps \
	/usr/share/hyprcore/gtk-theme \
	/usr/lib/x86_64-linux-gnu/hyprland/plugins \
	/usr/lib/hyprland/plugins \
	/usr/local/lib/hyprland/plugins \
	/usr/share/hyprcore/hyprbars \
	/usr/src/hyprcore/hyprbars 2>/dev/null || true
rm -f /usr/local/bin/gtk-* \
	/usr/share/wayland-sessions/hyprcore-hyprland.desktop \
	/usr/share/hyprcore/hyprcore-hyprland-session*.sh \
	/usr/share/hyprcore/hyprcore-hyprland-session-env.sh \
	/usr/share/hyprcore/hyprcore-wallpaper-hyprpaper.sh \
	/usr/share/applications/hyprcore-files.desktop \
	/usr/share/applications/hyprcore-settings.desktop \
	/usr/share/applications/hypr-settings.desktop \
	/usr/share/applications/hyprcore-logout.desktop \
	/usr/share/applications/hyprcore-restart.desktop \
	/usr/share/applications/hyprcore-reboot.desktop \
	/usr/share/applications/hyprcore-shutdown.desktop \
	/etc/systemd/user/thunar.service \
	/usr/local/share/applications/thunar.desktop \
	/usr/lib/environment.d/50-hyprcore-gtk-apps.conf \
	/etc/xdg/xfce4/helpers.rc 2>/dev/null || true
rm -rf /usr/local/share/dbus-1/services 2>/dev/null || true
rm -f /usr/local/bin/hyprcore-settings \
	/usr/local/bin/hyprcore-settings-panel \
	/usr/local/bin/hypr-settings \
	/usr/local/bin/hyprcore-change-background \
	/usr/local/bin/hyprcore-desktop-rmb \
	/usr/local/bin/hyprcore-datetime \
	/usr/local/bin/hyprcore-btop \
	/usr/local/bin/hyprcore-calendar \
	/usr/local/bin/hyprcore-waybar-click \
	/usr/local/bin/hyprcore-waybar-popover \
	/usr/local/bin/hyprcore-cava \
	/usr/local/bin/hyprcore-power-settings \
	/usr/local/bin/hyprcore-ensure-power-manager \
	/usr/local/bin/hyprcore-overview-defaults \
	/usr/local/bin/hyprcore-overview-toggle \
	/usr/local/bin/hyprcore-session-action 2>/dev/null || true

_strip_desktop_configs_from() {
	local root="$1"
	local name
	[[ -d "$root" ]] || return 0
	for name in "${DESKTOP_CONFIG_NAMES[@]}"; do
		rm -rf "${root}/configs/${name}" 2>/dev/null || true
	done
	rm -rf "${root}/.config/hypr" \
		"${root}/.config/waybar" \
		"${root}/.config/gtk-3.0" \
		"${root}/.config/gtk-4.0" \
		"${root}/.config/gtk-apps" \
		"${root}/.config/hyprcore-screensaver" 2>/dev/null || true
	rm -f "${root}/.config/systemd/user/hyprcore-screensaver-idle.service" \
		"${root}/.config/systemd/user/default.target.wants/hyprcore-screensaver-idle.service" \
		"${root}/.config/systemd/user/active-user.service" \
		"${root}/.config/systemd/user/default.target.wants/active-user.service" \
		"${root}/.config/systemd/user/ydotool.service" \
		"${root}/.config/systemd/user/default.target.wants/ydotool.service" \
		"${root}/.config/systemd/user/ydotool-remote.service" \
		"${root}/.config/systemd/user/default.target.wants/ydotool-remote.service" 2>/dev/null || true
	rm -rf "${root}/.config/active-user" \
		"${root}/.config/systemd/user/graphical-session.target.wants" 2>/dev/null || true
	rm -f "${root}/.config/mimeapps.list" \
		"${root}/.config/xdg-terminals.list" \
		"${root}/.config/gnome-xdg-terminals.list" 2>/dev/null || true
	rm -rf "${root}/Templates" \
		"${root}/.local/share/hyprcore" \
		"${root}/.local/bin/x-terminal-emulator" 2>/dev/null || true
}

# Desktop XDG folders from /etc/skel + xdg-user-dirs-update. Server homes stay flat.
XDG_USER_DIR_NAMES=(
	Desktop
	Documents
	Downloads
	Music
	Pictures
	Public
	Videos
	Templates
)

_write_server_user_dirs() {
	local dest="$1"
	mkdir -p "$dest"
	cat > "${dest}/user-dirs.conf" <<'EOF'
enabled=False
EOF
	cat > "${dest}/user-dirs.dirs" <<'EOF'
# Server profile: do not create Desktop/Documents/Downloads/…
XDG_DESKTOP_DIR="$HOME"
XDG_DOWNLOAD_DIR="$HOME"
XDG_TEMPLATES_DIR="$HOME"
XDG_PUBLICSHARE_DIR="$HOME"
XDG_DOCUMENTS_DIR="$HOME"
XDG_MUSIC_DIR="$HOME"
XDG_PICTURES_DIR="$HOME"
XDG_VIDEOS_DIR="$HOME"
EOF
}

_strip_xdg_user_dirs_from() {
	local root="$1"
	local name owner _dir
	[[ -d "$root" ]] || return 0
	for name in "${XDG_USER_DIR_NAMES[@]}"; do
		_dir="${root}/${name}"
		[[ -d "$_dir" ]] || continue
		# Empty, or only skel placeholders (.keep / .directory).
		if [[ -z "$(find "$_dir" -mindepth 1 -maxdepth 1 ! -name '.keep' ! -name '.directory' 2>/dev/null | head -n 1)" ]]; then
			rm -rf "$_dir"
		fi
	done
	_write_server_user_dirs "${root}/.config"
	if [[ "$root" == /home/* ]]; then
		owner=$(stat -c '%U:%G' "$root" 2>/dev/null || true)
		if [[ -n "${owner:-}" ]]; then
			chown "$owner" "${root}/.config/user-dirs.conf" "${root}/.config/user-dirs.dirs" 2>/dev/null || true
		fi
	fi
}

_strip_desktop_configs_from /etc/skel
_strip_xdg_user_dirs_from /etc/skel

# users module runs before this script — clear desktop drop-ins from created homes.
if [[ -d /home ]]; then
	for _home in /home/*; do
		[[ -d "$_home" ]] || continue
		_strip_desktop_configs_from "$_home"
		_strip_xdg_user_dirs_from "$_home"
	done
fi

# Stop xdg-user-dirs-update from recreating folders on later logins / new users.
mkdir -p /etc/xdg
printf 'enabled=False\n' >/etc/xdg/user-dirs.conf
rm -f /etc/xdg/autostart/xdg-user-dirs.desktop \
	/etc/xdg/autostart/xdg-user-dirs-gtk-update.desktop 2>/dev/null || true

if command -v systemctl >/dev/null 2>&1; then
	systemctl set-default multi-user.target || true
	systemctl disable lightdm.service 2>/dev/null || true
	systemctl mask lightdm.service 2>/dev/null || true
fi

if [[ -x /usr/local/sbin/hyprcore-enable-ssh ]]; then
	/usr/local/sbin/hyprcore-enable-ssh || true
else
	rm -f /etc/ssh/sshd_not_to_be_run
	systemctl enable ssh.service 2>/dev/null || systemctl enable ssh.socket 2>/dev/null || true
fi

echo "[hyprcore-server] Server profile complete (console + SSH)."
