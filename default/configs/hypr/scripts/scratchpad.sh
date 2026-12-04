#!/bin/sh
# Toggle the Hyprland scratchpad. An empty one only dims the desktop, so the
# first open starts a writing page.
name=scratch
special="special:${name}"

shown=$(hyprctl monitors -j | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d[0].get("specialWorkspace") or {}).get("name") or "")')
if [ "$shown" = "$special" ]; then
	hyprctl eval "hl.dispatch(hl.dsp.workspace.toggle_special(\"$name\"))"
	exit 0
fi

count=$(hyprctl clients -j | python3 -c 'import json,sys; name=sys.argv[1]; print(sum(1 for c in json.load(sys.stdin) if (c.get("workspace") or {}).get("name")==name))' "$special")
hyprctl eval "hl.dispatch(hl.dsp.workspace.toggle_special(\"$name\"))"
if [ "$count" = "0" ]; then
	hyprctl eval "hl.dispatch(hl.dsp.exec_cmd(\"python3 $HOME/.config/hypr/scripts/scratchpad.py\"))"
fi
