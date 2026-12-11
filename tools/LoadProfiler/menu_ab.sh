#!/bin/sh
# Interleaved A/B of main-menu -> coc loads: one launch per config per round.
# usage: menu_ab.sh CONFIG_FILE ROUNDS PREFIX
# CONFIG_FILE: one config per line, "label [menu_coc.py options...]" (shell words; # comments).
# Example lines:  base
#                 tex8 --ce texture_inflate_threads=8
#                 isal --file 'Data/F4SE/Plugins/AddictolCustom.toml:Additional:sZlibBackend="hybrid-isa-l"'
cd "$(dirname "$0")"
CONFIGS=$1; ROUNDS=${2:-3}; P=${3:-ab}
r=1
while [ "$r" -le "$ROUNDS" ]; do
    grep -v '^\s*\(#\|$\)' "$CONFIGS" | while IFS= read -r line; do
        eval "set -- $line"; label=$1; shift
        /c/Python314/python.exe -I menu_coc.py --label "$P-$label" --runs 1 "$@" < /dev/null 2>&1 | grep -E '^\{|Error|error' | sed "s/^/$label /" | cut -c1-260
    done
    r=$((r + 1))
done
