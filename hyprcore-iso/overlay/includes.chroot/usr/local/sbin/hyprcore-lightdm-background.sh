#!/bin/sh
# Copy the desktop wallpaper into a path the LightDM greeter can read.
# Prefers the newest per-user hyprCore wallpaper, then the installed default.
set -eu

dest_dir=/usr/share/backgrounds/hyprcore-greeter
dest="${dest_dir}/background.png"
mkdir -p "${dest_dir}"

src=""
newest=0
for candidate in /home/*/.local/share/hyprcore/background.png \
	/etc/skel/.local/share/hyprcore/background.png; do
	[ -r "${candidate}" ] || continue
	mtime="$(stat -c %Y "${candidate}" 2>/dev/null || echo 0)"
	if [ "${mtime}" -ge "${newest}" ]; then
		newest="${mtime}"
		src="${candidate}"
	fi
done

if [ -z "${src}" ]; then
	for candidate in \
		/usr/share/backgrounds/hyprcore-installed/background.png \
		/usr/share/backgrounds/neuronix-installed/background.png; do
		if [ -r "${candidate}" ]; then
			src="${candidate}"
			break
		fi
	done
fi

[ -n "${src}" ] || exit 0
if [ "${src}" != "${dest}" ]; then
	cp -f "${src}" "${dest}"
	chmod 0644 "${dest}"
fi
