#!/usr/bin/env bash
# Run from Build/hyprcore-iso; live-build cwd from default/metadata/debian.env.

set -euo pipefail
SCRIPT_ROOT="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_ROOT/.." && pwd)"
METADATA="$(cd "$SCRIPT_ROOT/../default/metadata" && pwd)"
# shellcheck source=/dev/null
source "$REPO_ROOT/share/hyprcore-personalize.sh"
PERSONALIZE="$(hyprcore_personalize_root "$REPO_ROOT")"
# shellcheck source=/dev/null
source "$METADATA/debian.env"
if [[ -r "$PERSONALIZE/metadata/debian.env" ]]; then
  # shellcheck source=/dev/null
  source "$PERSONALIZE/metadata/debian.env"
fi
_build_var="${HYPRCORE_BUILD_ROOT_VAR}"
_staging_sh="$(cd "$SCRIPT_ROOT/../share" && pwd)/hyprcore-build-staging.sh"
if [[ -r "$_staging_sh" ]]; then
  # shellcheck source=../share/hyprcore-build-staging.sh
  source "$_staging_sh"
  hyprcore_apply_build_staging "${HYPRCORE_BUILD_ROOT:-${!_build_var:-}}"
  BUILD_ROOT="$HYPRCORE_BUILD_ROOT"
else
  BUILD_ROOT="${HYPRCORE_BUILD_ROOT:-${!_build_var:-$HYPRCORE_BUILD_ROOT_DEFAULT}}"
fi

if [[ ! -d "$BUILD_ROOT/config" ]]; then
  echo "No live-build config — run first: cd $SCRIPT_ROOT && ./setup.sh" >&2
  exit 1
fi

if [[ ! -f "$BUILD_ROOT/.build/config" ]]; then
  echo "Missing stage file $BUILD_ROOT/.build/config." >&2
  echo "Fix: cd $SCRIPT_ROOT && ./setup.sh" >&2
  exit 1
fi

# Drop all binary stage markers so binary_chroot/binary_rootfs/iso always match
# the current chroot. Stale binary_chroot (after ./setup.sh reset chroot, or a
# failed build) caused: mksquashfs "Cannot stat source directory \"chroot\"".
shopt -s nullglob
_stale=( "$BUILD_ROOT"/.build/binary_* )
shopt -u nullglob
for _f in "${_stale[@]}"; do
  rm -f "$_f" 2>/dev/null || sudo rm -f "$_f"
done

cd "$BUILD_ROOT"
exec sudo lb build "$@"
