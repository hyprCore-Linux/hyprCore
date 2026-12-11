#!/bin/sh
# Fixed-width percent next to CPU / memory / volume rings.
kind=$1
dir="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/waybar-rings"
pct_file="$dir/$kind.pct"
tip_file="$dir/$kind.tooltip"

# Nudge the ring daemon the same way image modules do.
"$HOME/.config/waybar/scripts/stat-ring.sh" "$kind" >/dev/null 2>&1 || true

pct="--"
if [ -s "$pct_file" ]; then
  pct=$(tr -d '[:space:]' <"$pct_file")
fi
# Always 4 glyphs: space + 2 digits/dashes + %  (e.g. " 42%", "100%", " --%")
case "$pct" in
  ""|"--") text=" --%" ;;
  *)
    # shellcheck disable=SC2003
    n=$(expr "$pct" + 0 2>/dev/null || echo 0)
    if [ "$n" -ge 100 ]; then
      text="100%"
    elif [ "$n" -ge 10 ]; then
      text=$(printf ' %d%%' "$n")
    else
      text=$(printf '  %d%%' "$n")
    fi
    ;;
esac

tip="$kind"
if [ -s "$tip_file" ]; then
  tip=$(cat "$tip_file")
fi

printf '{"text":"%s","tooltip":"%s","class":"%s-value"}\n' "$text" "$tip" "$kind"
