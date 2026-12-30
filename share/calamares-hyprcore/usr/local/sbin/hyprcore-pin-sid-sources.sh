#!/usr/bin/env bash
# Let apt find the -dev and i386 packages that match libraries taken from sid.
#
# The pinned kernel and Hyprland pull newer libraries (libc6, libxcb, libinput…)
# from the sid snapshot, which is otherwise pinned at 100. Their -dev and i386
# packages must be the exact same version, but apt would only offer the trixie
# builds, so Desktop, Steam and plugin-build packages cannot be installed.
# Only libraries, -dev packages and programs already installed are pinned. Other
# binaries of the same source, such as Python bindings, stay on trixie. The
# snapshot is frozen, so nothing drifts.
set -euo pipefail

OUT="${HYPRCORE_SID_PIN_FILE:-/etc/apt/preferences.d/hyprcore-sid-libraries}"

# Installed packages that exist only in sid at their installed version.
installed="$(apt list --installed 2>/dev/null | awk -F'[/ ]' '
	$2 ~ /(^|,)unstable(,|$)/ && $2 !~ /(^|,)(old)?stable/ { print $1 }' | sort -u)"
if [[ -z "$installed" ]]; then
	rm -f "$OUT"
	echo "[hyprcore-sid-pin] no sid packages installed"
	exit 0
fi

sources="$(xargs dpkg-query -W -f='${source:Package}\n' <<<"$installed" 2>/dev/null | sort -u)"
siblings="$(apt-cache dumpavail | awk -v sources="$sources" '
	BEGIN { n = split(sources, a, "\n"); for (i = 1; i <= n; i++) want[a[i]] = 1 }
	/^Package: / { pkg = $2; src = $2 }
	/^Source: /  { src = $2 }
	/^$/ { if ((src in want) && pkg ~ /^lib|-dev(-bin)?$/) print pkg }' | sort -u)"

# Installed programs from those sources, such as curl, often need the exact
# library version. Without this apt removes them when the library moves to sid.
programs="$(dpkg-query -W -f='${db:Status-Abbrev} ${source:Package} ${Package}\n' | awk -v sources="$sources" '
	BEGIN { n = split(sources, a, "\n"); for (i = 1; i <= n; i++) want[a[i]] = 1 }
	$1 == "ii" && ($2 in want) && $3 !~ /^python3-/ { print $3 }' | sort -u)"

mkdir -p "$(dirname "$OUT")"
{
	echo "# Written by hyprcore-pin-sid-sources.sh"
	while read -r pkg; do
		[[ -n "$pkg" ]] || continue
		printf 'Package: %s %s:any\nPin: release a=unstable\nPin-Priority: 990\n\n' "$pkg" "$pkg"
	done < <(printf '%s\n' "$installed" "$siblings" "$programs" | sort -u)
	# GStreamer plugins must match the core release. The trixie plugins also need
	# an onnxruntime/libre2 pair that conflicts with the libre2 Hyprland uses.
	# gstreamer1.0-pipewire is left out: it follows PipeWire, which stays on trixie.
	if grep -qx 'gstreamer1.0' <<<"$sources"; then
		printf 'Package: gstreamer1.0-plugins-* gstreamer1.0-plugins-*:any libgst* libgst*:any libopenh264-* libopenh264-*:any\nPin: release a=unstable\nPin-Priority: 990\n\n'
	fi
} >"$OUT"
echo "[hyprcore-sid-pin] $(grep -c '^Package:' "$OUT") packages follow the sid snapshot"
