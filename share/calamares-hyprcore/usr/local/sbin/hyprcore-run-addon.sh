#!/usr/bin/env bash
# Run an optional Desktop add-on during a Calamares install.
#
# Calamares stops at the first command that fails, and these run before the
# bootloader is written. A missing download or renamed app must not leave the
# machine unbootable, so failures are logged and the install carries on.
# Everything is kept in /var/log/hyprcore-addons.log on the installed system.
set -uo pipefail

LOG="${HYPRCORE_ADDON_LOG:-/var/log/hyprcore-addons.log}"
script="${1:?usage: hyprcore-run-addon.sh SCRIPT}"
name="$(basename "$script")"

{
	echo "=== $name"
	if "$script"; then
		echo "=== $name: ok"
	else
		echo "=== $name: FAILED (exit $?), continuing the install"
	fi
} 2>&1 | tee -a "$LOG"
exit 0
