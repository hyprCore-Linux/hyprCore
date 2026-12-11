#!/bin/sh
# Fixed-width percent next to CPU / memory / volume rings.
kind=$1
dir="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/waybar-rings"
pct_file="$dir/$kind.pct"
tip_file="$dir/$kind.tooltip"

# Nudge the ring daemon the same way image modules do.
"$HOME/.config/waybar/scripts/stat-ring.sh" "$kind" >/dev/null 2>&1 || true

pct=""
if [ -s "$pct_file" ]; then
  pct=$(tr -d '[:space:]' <"$pct_file")
fi

# Fallback: parse "… 42%" from the tooltip if .pct is missing (stale daemon).
if [ -z "$pct" ] && [ -s "$tip_file" ]; then
  pct=$(sed -n 's/.*[^0-9]\([0-9][0-9]*\)%.*/\1/p; t; s/^\([0-9][0-9]*\)%.*/\1/p' "$tip_file" | head -1)
fi
# Volume tip is "Volume 35%"; memory tip ends with "(32%)".
if [ -z "$pct" ] && [ -s "$tip_file" ]; then
  pct=$(grep -oE '[0-9]+%' "$tip_file" | tail -1 | tr -d '%')
fi

# Always 4 glyphs: "100%", " 42%", "  7%", " --%"
case "$pct" in
  ""|"--") text=" --%" ;;
  *)
    n=$(printf '%s' "$pct" | tr -cd '0-9')
    [ -z "$n" ] && n=0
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
  tip=$(tr -d '\n' <"$tip_file" | sed 's/"/\\"/g')
fi

# CPU / RAM: light orange ≥50%, light red ≥80% (CSS classes warn / critical).
klass="${kind}-value"
case "$kind" in
  cpu|memory)
    n=$(printf '%s' "$pct" | tr -cd '0-9')
    [ -z "$n" ] && n=0
    if [ "$n" -ge 80 ]; then
      klass="${klass} critical"
    elif [ "$n" -ge 50 ]; then
      klass="${klass} warn"
    fi
    ;;
esac

printf '{"text":"%s","tooltip":"%s","class":"%s"}\n' "$text" "$tip" "$klass"
