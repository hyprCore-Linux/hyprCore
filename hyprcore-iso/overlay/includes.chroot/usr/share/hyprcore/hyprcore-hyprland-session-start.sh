#!/bin/sh
# Hyprland exec-once: waybar, mako, hyprpaper, polkit, live Calamares.
#
# Helpers may live under:
#   ~/.local/share/hyprcore/   (user-vendored)
#   /usr/share/hyprcore/       (ISO / package install)

set -e

_hc_share() {
	_name="$1"
	for _d in \
		"${HOME}/.local/share/hyprcore" \
		/usr/share/hyprcore
	do
		if [ -r "${_d}/${_name}" ]; then
			printf '%s' "${_d}/${_name}"
			return 0
		fi
	done
	return 1
}

_env_sh="$(_hc_share hyprcore-hyprland-session-env.sh || true)"
if [ -n "${_env_sh}" ]; then
	# shellcheck disable=SC1090
	. "${_env_sh}"
	if command -v hyprcore_hyprland_session_env >/dev/null 2>&1; then
		hyprcore_hyprland_session_env
	fi
fi

_log_sh="$(_hc_share hyprcore-session-log.sh || true)"
if [ -n "${_log_sh}" ]; then
	# shellcheck disable=SC1090
	. "${_log_sh}"
	if command -v hyprcore_session_log >/dev/null 2>&1; then
		hyprcore_session_log "hyprland" ""
	fi
fi

# Drop stale Hyprland instance dirs left after an unclean logout (old sockets confuse tools).
_hypr_rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/hypr"
if [ -d "${_hypr_rt}" ]; then
	_cur="${HYPRLAND_INSTANCE_SIGNATURE:-}"
	for _d in "${_hypr_rt}"/*/; do
		[ -d "${_d}" ] || continue
		_name="$(basename "${_d}")"
		[ -n "${_cur}" ] && [ "${_name}" = "${_cur}" ] && continue
		rm -rf "${_d}" 2>/dev/null || true
	done
fi

# Wallpaper via hyprpaper (0.8+ uses wallpaper { path = ... }, not preload=)
_wall=""
_live=0
grep -qw boot=live /proc/cmdline 2>/dev/null && _live=1

if [ "${_live}" -eq 1 ] && [ -r "${HOME}/.local/share/hyprcore/background.png" ]; then
	_wall="${HOME}/.local/share/hyprcore/background.png"
else
	for _cand in \
		"${HOME}/.local/share/hyprcore/background.png" \
		/usr/share/backgrounds/hyprcore-installed/background.png \
		/usr/share/backgrounds/hyprcore-installed/background.jpg
	do
		if [ -r "${_cand}" ]; then
			_wall="${_cand}"
			break
		fi
	done
fi

# Last resort: any image in installed wallpapers dir
if [ -z "${_wall}" ] && [ -d /usr/share/backgrounds/hyprcore-installed ]; then
	_wall="$(find /usr/share/backgrounds/hyprcore-installed -type f \( -name '*.png' -o -name '*.jpg' -o -name '*.jpeg' -o -name '*.webp' \) | head -1 || true)"
fi

_wall_sh="$(_hc_share hyprcore-wallpaper-hyprpaper.sh || true)"
if [ -n "${_wall}" ] && [ -n "${_wall_sh}" ]; then
	# shellcheck disable=SC1090
	. "${_wall_sh}"
	_conf="${HOME}/.config/hypr/hyprpaper.conf"
	_rewrite=0
	if [ ! -f "${_conf}" ]; then
		_rewrite=1
	elif grep -qE 'preload\s*=' "${_conf}" 2>/dev/null; then
		_old="$(sed -n 's/^wallpaper\s*=\s*[^,]*,\s*//p;s/^[[:space:]]*path[[:space:]]*=[[:space:]]*//p' "${_conf}" | head -1)"
		[ -r "${_old}" ] && _wall="${_old}"
		_rewrite=1
	else
		_cur="$(sed -n 's/^[[:space:]]*path[[:space:]]*=[[:space:]]*//p' "${_conf}" | head -1)"
		if [ -z "${_cur}" ] || [ ! -r "${_cur}" ]; then
			_rewrite=1
		fi
		if [ "${_live}" -eq 1 ]; then
			_rewrite=1
		fi
	fi
	if [ "${_rewrite}" -eq 1 ]; then
		if command -v hyprcore_wallpaper_write_conf >/dev/null 2>&1; then
			hyprcore_wallpaper_write_conf "${_wall}"
		fi
	fi
fi
if command -v hyprpaper >/dev/null 2>&1; then
	pkill -x hyprpaper 2>/dev/null || true
	hyprpaper &
fi

# Publish compositor env to user systemd, then bring portals up cleanly.
if command -v dbus-update-activation-environment >/dev/null 2>&1; then
	dbus-update-activation-environment --systemd \
		WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_DESKTOP \
		HYPRLAND_INSTANCE_SIGNATURE \
		GSK_RENDERER GTK_THEME QT_QPA_PLATFORM QT_QPA_PLATFORMTHEME GTK_ICON_THEME XDG_ICON_THEME \
		DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR 2>/dev/null || true
fi
if command -v systemctl >/dev/null 2>&1; then
	systemctl --user reset-failed \
		xdg-desktop-portal-hyprland.service \
		xdg-desktop-portal-gtk.service \
		xdg-desktop-portal.service \
		2>/dev/null || true
	systemctl --user stop \
		xdg-desktop-portal-hyprland.service \
		xdg-desktop-portal-gtk.service \
		xdg-desktop-portal.service \
		2>/dev/null || true
	(
		i=0
		while [ "${i}" -lt 50 ]; do
			[ -n "${WAYLAND_DISPLAY:-}" ] && [ -S "${XDG_RUNTIME_DIR}/${WAYLAND_DISPLAY}" ] && break
			i=$((i + 1))
			sleep 0.1
		done
		systemctl --user start xdg-desktop-portal-gtk.service 2>/dev/null || true
		systemctl --user start xdg-desktop-portal-hyprland.service 2>/dev/null || true
		systemctl --user start xdg-desktop-portal.service 2>/dev/null || true
	) &
fi

"$HOME/.config/waybar/scripts/launch.sh" &
mako &
mkdir -p "${HOME}/Pictures" "${HOME}/Videos" "${HOME}/Downloads" "${HOME}/Documents" 2>/dev/null || true
if command -v swayosd-server >/dev/null 2>&1; then
	swayosd-server &
fi

if [ -x /usr/local/bin/hyprcore-ensure-power-manager ]; then
	/usr/local/bin/hyprcore-ensure-power-manager &
elif command -v xfce4-power-manager >/dev/null 2>&1; then
	xfce4-power-manager --daemon &
fi


# Match Waybar / shell chrome to the active GTK suite theme.
if [ -f /usr/share/hyprcore/gtk-theme/python/gtk_theme.py ]; then
	(
		_i=0
		while [ "${_i}" -lt 40 ]; do
			if command -v hyprctl >/dev/null 2>&1 && hyprctl version >/dev/null 2>&1; then
				break
			fi
			_i=$((_i + 1))
			sleep 0.25
		done
		sleep 5
		export HYPRCORE_THEME_NO_HYPR_RELOAD=1
		_py=/usr/share/hyprcore/gtk-theme/python
		export PYTHONPATH="${_py}${PYTHONPATH:+:$PYTHONPATH}"
		python3 -c "from gtk_theme import sync_desktop_theme; sync_desktop_theme()" >/dev/null 2>&1 || true
	) &
fi

POLKIT_AGENT=""
for _p in /usr/libexec/polkit-gnome-authentication-agent-1 \
	/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1 \
	/usr/libexec/polkit-mate-authentication-agent-1; do
	if [ -x "${_p}" ]; then POLKIT_AGENT="${_p}"; break; fi
done
if [ -n "${POLKIT_AGENT}" ]; then
	_polkit_display="${DISPLAY:-}"
	if [ -z "${_polkit_display}" ]; then
		if [ -S /tmp/.X11-unix/X0 ]; then
			_polkit_display=:0
		elif [ -S /tmp/.X11-unix/X1 ]; then
			_polkit_display=:1
		fi
	fi
	case "${POLKIT_AGENT}" in
	*polkit-mate*)
		env GDK_BACKEND=x11 DISPLAY="${_polkit_display:-:0}" "${POLKIT_AGENT}" &
		;;
	*)
		"${POLKIT_AGENT}" &
		;;
	esac
fi

if grep -qw boot=live /proc/cmdline 2>/dev/null; then
	_lock="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/hyprcore-calamares.lock"
	if ! pgrep -x calamares >/dev/null 2>&1; then
		pkill -f '/usr/bin/calamares-install-debian' 2>/dev/null || true
		pkill -f 'hyprcore-calamares-live' 2>/dev/null || true
		rm -f "${_lock}"
	fi
	_cal=""
	command -v hyprcore-calamares-live >/dev/null 2>&1 && _cal=hyprcore-calamares-live
	if [ -n "${_cal}" ]; then
		if command -v flock >/dev/null 2>&1; then
			(
				flock -n 9 || exit 0
				exec "${_cal}"
			) 9>"${_lock}" &
		else
			if [ ! -f "${_lock}" ]; then
				: >"${_lock}"
				"${_cal}" &
			fi
		fi
	fi
fi

_hooks="$(_hc_share hyprcore-run-user-hooks.sh || true)"
if [ -n "${_hooks}" ] && [ -x "${_hooks}" ]; then
	"${_hooks}" &
fi
