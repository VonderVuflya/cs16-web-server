#!/usr/bin/env bash
set -euo pipefail
umask 077

ops=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [[ $# != 2 ]]; then
    printf 'Usage: %s SSH_HOST CONTAINER\n' "$0" >&2
    exit 2
fi
host=$1
container=$2
[[ $container =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || exit 2

target=${CS16_PLUGIN_SNAPSHOT:-$ops/.local/plugins}
mkdir -p "$(dirname -- "$target")"
archive=$(mktemp "$(dirname -- "$target")/plugins.XXXXXX")
trap 'rm -f -- "$archive"' EXIT

# The server-side list only selects release files. In particular it never reads
# configs/, logs/, csstats.dat, the startup script or any control mount.
ssh -T -o BatchMode=yes -- "$host" "docker exec -i '$container' sh -s" >"$archive" <<'REMOTE'
set -eu
cd /xashds/cstrike
{
    printf '%s\n' addons/metamod/metamod_i386.so \
        addons/amxmodx/dlls/amxmodx_mm_i386.so \
        addons/amxmodx/data/csstats.amxx \
        addons/amxmodx/scripting/amxxpc \
        addons/amxmodx/scripting/amxxpc32.so
    find addons/amxmodx/modules -maxdepth 1 -type f -name '*_i386.so'
    find addons/amxmodx/plugins -maxdepth 1 -type f -name '*.amxx'
    find addons/amxmodx/data/lang addons/amxmodx/data/gamedata -type f -name '*.txt'
    find addons/amxmodx/scripting/include -maxdepth 1 -type f -name '*.inc'
} | LC_ALL=C sort | tar -cf - -T -
REMOTE

python3 "$ops/import-plugins.py" "$archive" "$target"
