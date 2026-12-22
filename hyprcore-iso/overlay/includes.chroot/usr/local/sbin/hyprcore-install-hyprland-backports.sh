#!/usr/bin/env bash
# Install Hyprland 0.56.2 stack for hyprCore (live hook 997 + Calamares Desktop).
#
# Filename kept as *-backports.sh for Calamares / merge script compatibility.
#
# Target OS: Debian 13 (trixie).
# - hyprland / hyprland-dev: 0.56.2+ds-3 from snapshot.debian.org
# - hyprpaper and the rest of the stack: the same snapshot, not today's sid.
#   Current sid is Hyprland 0.57 and no longer has the libraries 0.56.2 needs
#   (libhyprtoolkit6, libre2-11-absl20260526, libstdc++6 16).
# Kernel is handled separately by hyprcore-install-kernel-latest.sh.
set -euo pipefail

HYPRLAND_VER="${HYPRCORE_HYPRLAND_VER:-0.56.2+ds-3}"
HYPRLAND_SNAPSHOT="${HYPRCORE_HYPRLAND_SNAPSHOT:-20260914T142711Z}"
# 0.8.4-1+b2 is the sid hyprpaper in the 0.56.2 snapshot. 0.8.5 needs a newer stack.
HYPR_PAPER_VER="${HYPRCORE_HYPR_PAPER_VER:-0.8.4-1+b2}"

_log() { printf '[hyprcore-hyprland] %s\n' "$*"; }

_suite() {
	# shellcheck disable=SC1091
	. /etc/os-release 2>/dev/null || true
	printf '%s' "${VERSION_CODENAME:-trixie}"
}

_ensure_sid_apt() {
	mkdir -p /etc/apt/sources.list.d /etc/apt/preferences.d

	# Drop legacy NVIDIA / LTS kernel freezes — latest Debian 13 kernel is OK.
	rm -f /etc/apt/preferences.d/hyprcore-kernel-lts \
		/etc/apt/preferences.d/hyprcore-kernel-latest \
		/etc/dkms/nvidia-current.conf \
		/etc/apt/sources.list.d/hyprland-0.56-sid.list

	cat >/etc/apt/sources.list.d/hyprcore-sid.list <<EOF
# Frozen sid from the Hyprland ${HYPRLAND_VER} snapshot.
# Today's sid has moved to 0.57 and dropped this stack's libraries.
# Only used with: apt-get install -t unstable …
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/${HYPRLAND_SNAPSHOT} sid main contrib non-free non-free-firmware
EOF

	cat >/etc/apt/preferences.d/hyprcore-sid <<'EOF'
Package: *
Pin: release a=unstable
Pin-Priority: 100
EOF

	# Never pull sid kernels; use trixie / trixie-backports instead.
	cat >/etc/apt/preferences.d/hyprcore-kernel-sid <<'EOF'
Package: linux-*
Pin: release a=unstable
Pin-Priority: -1
EOF

	# Hold the compositor on 0.56.2 even if sid advances to 0.57+.
	cat >/etc/apt/preferences.d/hyprcore-hyprland-056 <<EOF
Package: hyprland
Pin: version ${HYPRLAND_VER}
Pin-Priority: 1001

Package: hyprland-dev
Pin: version ${HYPRLAND_VER}
Pin-Priority: 1001
EOF

	# Hold hyprpaper on the snapshot build so a newer sid upload cannot replace it.
	rm -f /etc/apt/preferences.d/hyprcore-hyprpaper-084 \
		/etc/apt/preferences.d/hyprcore-hyprpaper-085
	cat >/etc/apt/preferences.d/hyprcore-hyprpaper-084 <<EOF
Package: hyprpaper
Pin: version ${HYPR_PAPER_VER}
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

	_log "install Hyprland ${HYPRLAND_VER} + hyprpaper ${HYPR_PAPER_VER} from snapshot ${HYPRLAND_SNAPSHOT} (suite=$(_suite))"
	# Apt 3 treats a .deb path as the package name when that name is in the
	# archive ("selecting hyprland instead of /path.deb"), then resolves
	# dependencies against trixie. Ask the frozen snapshot for the whole stack.
	local -a pkgs=(
		"hyprland=${HYPRLAND_VER}"
		"hyprpaper=${HYPR_PAPER_VER}"
		xdg-desktop-portal-hyprland
		hyprland-guiutils
		hyprpicker
		hyprlock
		ydotool
	)
	if [[ "${with_dev}" -eq 1 ]]; then
		pkgs+=("hyprland-dev=${HYPRLAND_VER}")
	fi
	# Trixie libre2 cannot load Hyprland 0.56; provide a private RE2 first.
	if [[ -x /usr/local/sbin/hyprcore-hyprland-re2.sh ]]; then
		/usr/local/sbin/hyprcore-hyprland-re2.sh
	fi
	apt-get install -y -t unstable "${pkgs[@]}"
	if [[ -x /usr/local/sbin/hyprcore-hyprland-re2.sh ]]; then
		/usr/local/sbin/hyprcore-hyprland-re2.sh
	fi

	_log "versions:"
	dpkg -l hyprland hyprpaper xdg-desktop-portal-hyprland hyprland-guiutils hyprpicker hyprlock \
		| awk '/^ii/{print "  "$2" "$3}'
}

_install_stack "${1:-}"
_log "OK."
