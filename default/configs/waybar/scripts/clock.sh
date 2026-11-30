#!/bin/sh
# Waybar clock: 01:11PM Sun Nov 29th
python3 - <<'PY'
from datetime import datetime

now = datetime.now()
day = now.day
if 11 <= day <= 13:
    suffix = "th"
else:
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
print(now.strftime(f"%I:%M %p %a %b {day}{suffix}"))
PY
