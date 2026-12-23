#!/usr/bin/env bash
# Keep Hyprland 0.56.2 working when the system libre2 is the Trixie build.
# Hyprland needs libre2-11-absl20260526; Trixie kdenlive/onnxruntime need
# libre2-11-absl20240722. Install a private RE2 for Hyprland and wrap the
# compositor binaries so both stacks can stay installed.
set -euo pipefail

RE2_VER="${HYPRCORE_HYPRLAND_RE2_VER:-20251105-1+b3}"
RE2_DIR="${HYPRCORE_HYPRLAND_RE2_DIR:-/usr/local/lib/hyprcore/re2-20251105}"
DEB_CACHE="${HYPRCORE_HYPRLAND_DEBDIR:-/usr/share/hyprcore/debs/hyprland-0.56}"
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
MULTIARCH="$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo x86_64-linux-gnu)"
WRAP_SUFFIX=".hyprcore-re2"
PROVIDE_PKG="hyprcore-hyprland-re2"

_log() { printf '[hyprcore-hyprland-re2] %s\n' "$*"; }
_warn() { printf '[hyprcore-hyprland-re2] WARNING: %s\n' "$*" >&2; }

_need_root() {
	if [[ "$(id -u)" -ne 0 ]]; then
		_warn "run as root"
		exit 1
	fi
}

_re2_deb() {
	local cand
	for cand in \
		"${DEB_CACHE}/libre2-11_${RE2_VER}_${ARCH}.deb" \
		"/var/cache/apt/archives/libre2-11_${RE2_VER}_${ARCH}.deb"; do
		if [[ -s "${cand}" ]]; then
			printf '%s' "${cand}"
			return 0
		fi
	done
	return 1
}

_system_re2_ok() {
	local bin="" sys sym
	# Hyprland 0.56 needs the string_view FullMatchN ABI. ldd is not enough:
	# the compositor has cap_sys_nice, so a later rpath can hide a bad system lib.
	sys="/usr/lib/${MULTIARCH}/libre2.so.11"
	sym='_ZN3re23RE210FullMatchNESt17basic_string_viewIcSt11char_traitsIcEERKS0_PKPKNS0_3ArgEi'
	if [[ ! -e "${sys}" ]] || ! grep -aFq "${sym}" "${sys}"; then
		return 1
	fi
	if [[ -x /usr/bin/Hyprland${WRAP_SUFFIX} ]]; then
		bin=/usr/bin/Hyprland${WRAP_SUFFIX}
	elif [[ -x /usr/bin/Hyprland ]] && ! grep -q 'hyprcore-hyprland-re2' /usr/bin/Hyprland 2>/dev/null; then
		bin=/usr/bin/Hyprland
	elif [[ -x /usr/bin/hyprctl${WRAP_SUFFIX} ]]; then
		bin=/usr/bin/hyprctl${WRAP_SUFFIX}
	elif [[ -x /usr/bin/hyprctl ]] && ! grep -q 'hyprcore-hyprland-re2' /usr/bin/hyprctl 2>/dev/null; then
		bin=/usr/bin/hyprctl
	fi
	[[ -n "${bin}" ]] || return 1
	ldd -r "${bin}" 2>&1 | grep -q 'undefined symbol: _ZN3re2' && return 1
	"${bin}" --help >/dev/null 2>&1 || "${bin}" version >/dev/null 2>&1
}

_install_private_re2() {
	local deb tmp
	deb="$(_re2_deb)" || {
		_warn "missing libre2-11_${RE2_VER}_${ARCH}.deb"
		return 1
	}
	mkdir -p "${DEB_CACHE}" "${RE2_DIR}"
	if [[ "${deb}" != "${DEB_CACHE}/libre2-11_${RE2_VER}_${ARCH}.deb" ]]; then
		cp -f "${deb}" "${DEB_CACHE}/libre2-11_${RE2_VER}_${ARCH}.deb"
	fi
	tmp="$(mktemp -d)"
	dpkg-deb -x "${deb}" "${tmp}"
	install -m 0644 "${tmp}/usr/lib/${MULTIARCH}/libre2.so.11.0.0" "${RE2_DIR}/libre2.so.11.0.0"
	ln -sfn libre2.so.11.0.0 "${RE2_DIR}/libre2.so.11"
	rm -rf "${tmp}"
	_log "private RE2 ${RE2_VER} in ${RE2_DIR}"
}

_install_provide_pkg() {
	local tmp
	tmp="$(mktemp -d)"
	mkdir -p "${tmp}/DEBIAN" "${tmp}${RE2_DIR}"
	install -m 0644 "${RE2_DIR}/libre2.so.11.0.0" "${tmp}${RE2_DIR}/libre2.so.11.0.0"
	ln -sfn libre2.so.11.0.0 "${tmp}${RE2_DIR}/libre2.so.11"
	cat >"${tmp}/DEBIAN/control" <<EOF
Package: ${PROVIDE_PKG}
Version: ${RE2_VER}
Architecture: ${ARCH}
Depends: libabsl20260526
Provides: libre2-11-absl20260526
Conflicts: 
Replaces: 
Section: libs
Priority: optional
Maintainer: hyprCore
Description: Private RE2 ABI for Hyprland 0.56
 Hyprland 0.56.2 needs libre2-11-absl20260526. Debian 13 desktop packages
 such as kdenlive need the Trixie libre2 ABI. This package supplies the
 Hyprland RE2 in ${RE2_DIR} without replacing the system library.
EOF
	dpkg-deb --build "${tmp}" "/tmp/${PROVIDE_PKG}_${RE2_VER}_${ARCH}.deb" >/dev/null
	if ! dpkg-query -W -f='${Status}' libabsl20260526 2>/dev/null | grep -q 'install ok installed'; then
		DEBIAN_FRONTEND=noninteractive apt-get install -y libabsl20260526 \
			|| DEBIAN_FRONTEND=noninteractive apt-get install -y -t unstable libabsl20260526
	fi
	dpkg -i "/tmp/${PROVIDE_PKG}_${RE2_VER}_${ARCH}.deb"
	rm -rf "${tmp}"
}

_write_wrapper() {
	local dest="$1" real="$2"
	cat >"${dest}" <<EOF
#!/bin/sh
# hyprcore-hyprland-re2
RE2_DIR="${RE2_DIR}"
if [ -d "\$RE2_DIR" ]; then
	LD_LIBRARY_PATH="\$RE2_DIR\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
	export LD_LIBRARY_PATH
fi
exec "${real}" "\$@"
EOF
	chmod 0755 "${dest}"
}

_wrap_bin() {
	local path="$1"
	local diverted="${path}${WRAP_SUFFIX}"
	if [[ -L "${path}" ]]; then
		return 0
	fi
	if [[ -x "${diverted}" ]]; then
		_write_wrapper "${path}" "${diverted}"
		return 0
	fi
	if [[ ! -e "${path}" ]]; then
		return 0
	fi
	if grep -q 'hyprcore-hyprland-re2' "${path}" 2>/dev/null; then
		return 0
	fi
	dpkg-divert --local --divert "${diverted}" --rename --add "${path}"
	_write_wrapper "${path}" "${diverted}"
}

_unwrap_bin() {
	local path="$1"
	local diverted="${path}${WRAP_SUFFIX}"
	if [[ -f "${path}" ]] && grep -q 'hyprcore-hyprland-re2' "${path}" 2>/dev/null; then
		rm -f "${path}"
	fi
	if dpkg-divert --list "${path}" | grep -q .; then
		dpkg-divert --local --rename --remove "${path}"
	elif [[ -e "${diverted}" && ! -e "${path}" ]]; then
		mv -f "${diverted}" "${path}"
	fi
}

_wrap_hyprland() {
	_wrap_bin /usr/bin/Hyprland
	_wrap_bin /usr/bin/hyprctl
}

_apply_private_loader() {
	# cap_sys_nice puts Hyprland in secure-execution mode, which ignores
	# LD_LIBRARY_PATH. The wrapper cannot load the private RE2 that way.
	local bin="/usr/bin/Hyprland${WRAP_SUFFIX}"
	[[ -x "${bin}" ]] || bin=/usr/bin/Hyprland
	[[ -x "${bin}" ]] || return 0
	if ! command -v patchelf >/dev/null 2>&1; then
		DEBIAN_FRONTEND=noninteractive apt-get install -y patchelf || {
			_warn "patchelf is required to load the private RE2"
			return 1
		}
	fi
	patchelf --set-rpath "${RE2_DIR}" "${bin}"
	if command -v setcap >/dev/null 2>&1; then
		setcap cap_sys_nice=ep "${bin}" || _warn "could not restore cap_sys_nice on ${bin}"
	fi
	_log "Hyprland rpath ${RE2_DIR}"
}

_pin_trixie_re2() {
	# Keep apt from upgrading system libre2 and removing kdenlive.
	if dpkg-query -W -f='${Version}' libre2-11 2>/dev/null | grep -qx '20240702-3+b1'; then
		cat >/etc/apt/preferences.d/hyprcore-libre2-trixie <<'EOF'
Package: libre2-11
Pin: version 20240702-3+b1
Pin-Priority: 1001
EOF
	fi
}

_need_root

if _system_re2_ok; then
	_log "system libre2 already loads Hyprland; wrappers not required"
	_unwrap_bin /usr/bin/Hyprland
	_unwrap_bin /usr/bin/hyprctl
	exit 0
fi

_install_private_re2
_install_provide_pkg
_pin_trixie_re2
_wrap_hyprland
_apply_private_loader
_log "OK"
