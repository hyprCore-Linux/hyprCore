#!/usr/bin/env bash
# Install the pinned kernel: 7.3.10+deb14.
# Current sid has moved to 7.3.11, so this uses a snapshot that still has 7.3.10.
# Headers are required so the NVIDIA .run driver can build modules.
set -euo pipefail

KERNEL_VER="${HYPRCORE_KERNEL_VER:-7.3.10+deb14-amd64}"
KERNEL_PKG_VER="${HYPRCORE_KERNEL_PKG_VER:-7.3.10-1}"
SNAPSHOT="${HYPRCORE_SID_SNAPSHOT:-20261223T120000Z}"

_log() { printf '[hyprcore-kernel] %s\n' "$*"; }

mkdir -p /etc/apt/sources.list.d /etc/apt/preferences.d

rm -f /etc/apt/preferences.d/hyprcore-kernel-lts \
	/etc/dkms/nvidia-current.conf \
	/etc/apt/preferences.d/hyprcore-kernel-sid

cat >/etc/apt/sources.list.d/hyprcore-sid.list <<EOF
# Snapshot sid used for the pinned kernel and Hyprland packages.
deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/${SNAPSHOT} sid main contrib non-free non-free-firmware
EOF

cat >/etc/apt/preferences.d/hyprcore-kernel-latest <<EOF
Package: linux-image-${KERNEL_VER}
Pin: version ${KERNEL_PKG_VER}
Pin-Priority: 1001

Package: linux-headers-${KERNEL_VER}
Pin: version ${KERNEL_PKG_VER}
Pin-Priority: 1001

Package: linux-image-amd64
Pin: version ${KERNEL_PKG_VER}
Pin-Priority: 1001

Package: linux-headers-amd64
Pin: version ${KERNEL_PKG_VER}
Pin-Priority: 1001
EOF

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq

_log "install linux-image-${KERNEL_VER} + headers ${KERNEL_PKG_VER} from snapshot ${SNAPSHOT}"
apt-get install -y -t unstable \
	"linux-image-${KERNEL_VER}=${KERNEL_PKG_VER}" \
	"linux-headers-${KERNEL_VER}=${KERNEL_PKG_VER}" \
	"linux-image-amd64=${KERNEL_PKG_VER}" \
	"linux-headers-amd64=${KERNEL_PKG_VER}"

# live-build's GRUB generator does `basename vmlinuz-*amd64`. With two
# kernels, basename treats the second filename as a suffix and the default
# menu entry stays on the older image.
mapfile -t versions < <(ls -1 /boot/vmlinuz-* 2>/dev/null | sed 's|.*/vmlinuz-||' | sort -V)
if ((${#versions[@]} > 1)); then
	latest="${KERNEL_VER}"
	_log "keeping kernel ${latest}; removing older images"
	for ver in "${versions[@]}"; do
		[[ "$ver" == "$latest" ]] && continue
		_log "removing ${ver}"
		apt-get purge -y "linux-image-${ver}" "linux-headers-${ver}" || true
		rm -f "/boot/vmlinuz-${ver}" "/boot/initrd.img-${ver}" \
			"/boot/System.map-${ver}" "/boot/config-${ver}"
	done
fi

_log "versions:"
dpkg -l "linux-image-${KERNEL_VER}" "linux-headers-${KERNEL_VER}" linux-image-amd64 linux-headers-amd64 2>/dev/null \
	| awk '/^ii/{print "  "$2" "$3}'
ls -1 /boot/vmlinuz-* 2>/dev/null | sed 's|.*/|  |'
_log "OK."
