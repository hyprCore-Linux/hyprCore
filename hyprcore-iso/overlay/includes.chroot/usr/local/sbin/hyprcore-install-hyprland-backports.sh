#!/usr/bin/env bash
# Install the pinned Hyprland stack.
#
# Filename kept as *-backports.sh for Calamares / merge script compatibility.
#
# - hyprland / hyprland-dev: 0.57.2+ds-1+b1
# - hyprpaper: 0.8.5-1+b1 (same 0.8.5; snapshot sid rebuilt the package)
# - hyprlock: 0.9.7-1+b1 (same 0.9.7; snapshot sid rebuilt the package)
# Current sid has moved on, so this uses snapshot 20261223T120000Z.
# Kernel is handled separately by hyprcore-install-kernel-latest.sh.
set -euo pipefail

HYPRLAND_VER="${HYPRCORE_HYPRLAND_VER:-0.57.2+ds-1+b1}"
HYPR_PAPER_VER="${HYPRCORE_HYPR_PAPER_VER:-0.8.5-1+b1}"
HYPR_LOCK_VER="${HYPRCORE_HYPR_LOCK_VER:-0.9.7-1+b1}"
SNAPSHOT="${HYPRCORE_SID_SNAPSHOT:-20261223T120000Z}"

_log() { printf '[hyprcore-hyprland] %s\n' "$*"; }

_ensure_sid_apt() {
	mkdir -p /etc/apt/sources.list.d /etc/apt/preferences.d

	rm -f /etc/apt/preferences.d/hyprcore-kernel-lts \
		/etc/dkms/nvidia-current.conf \
		/etc/apt/sources.list.d/hyprland-0.56-sid.list \
		/etc/apt/preferences.d/hyprcore-kernel-sid

	cat >/etc/apt/sources.list.d/hyprcore-sid.list <<EOF
# Snapshot sid used for the pinned Hyprland packages.
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/${SNAPSHOT} sid main contrib non-free non-free-firmware
EOF

	cat >/etc/apt/preferences.d/hyprcore-sid <<'EOF'
Package: *
Pin: release a=unstable
Pin-Priority: 100
EOF

	cat >/etc/apt/preferences.d/hyprcore-hyprland-056 <<EOF
Package: hyprland
Pin: version ${HYPRLAND_VER}
Pin-Priority: 1001

Package: hyprland-dev
Pin: version ${HYPRLAND_VER}
Pin-Priority: 1001
EOF

	cat >/etc/apt/preferences.d/hyprcore-hyprpaper-085 <<EOF
Package: hyprpaper
Pin: version ${HYPR_PAPER_VER}
Pin-Priority: 1001

Package: hyprlock
Pin: version ${HYPR_LOCK_VER}
Pin-Priority: 1001
EOF
}

_install_stack() {
	local with_dev=0
	case "${1:-}" in
		--with-dev) with_dev=1 ;;
	esac

	export DEBIAN_FRONTEND=noninteractive
	_ensure_sid_apt
	apt-get update -qq

	_log "install Hyprland ${HYPRLAND_VER} + hyprpaper ${HYPR_PAPER_VER} + hyprlock ${HYPR_LOCK_VER} from snapshot ${SNAPSHOT}"
	local -a pkgs=(
		"hyprland=${HYPRLAND_VER}"
		"hyprpaper=${HYPR_PAPER_VER}"
		"hyprlock=${HYPR_LOCK_VER}"
		xdg-desktop-portal-hyprland
		hyprland-guiutils
		hyprpicker
		ydotool
	)
	if [[ "${with_dev}" -eq 1 ]]; then
		pkgs+=("hyprland-dev=${HYPRLAND_VER}")
	fi
	# -t unstable is required: sid packages are pinned at 100, so a plain
	# install cannot pull sid libraries such as libinput 1.33.
	apt-get install -y -t unstable "${pkgs[@]}"

	_log "versions:"
	dpkg -l hyprland hyprpaper xdg-desktop-portal-hyprland hyprland-guiutils hyprpicker hyprlock \
		| awk '/^ii/{print "  "$2" "$3}'
}

_install_stack "${1:-}"
# Match -dev and i386 packages to the libraries this step took from sid.
/usr/local/sbin/hyprcore-pin-sid-sources.sh
_log "OK."
