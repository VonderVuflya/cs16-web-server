#!/usr/bin/env bash
set -euo pipefail

ops=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(dirname -- "$ops")
artifacts=${CS16_ARTIFACTS:-$ops/.local/artifacts}
snapshot=${CS16_PLUGIN_SNAPSHOT:-$ops/.local/plugins}
project=${CS16_PROJECT:-cs16-staging}
room_image=${CS16_ROOM_IMAGE:-$project-room:local}
engine=ghcr.io/balintsoos/cs16-web-server@sha256:75a410e3406cbc525329df93216c740ca76d92d45b0da7e850ef762b4f106148
metamod=${CS16_PATCHED_METAMOD:-$snapshot/addons/metamod/metamod_i386.so}

mkdir -p "$artifacts"
artifacts=$(CDPATH= cd -- "$artifacts" && pwd)
work=$(mktemp -d "$artifacts/.prepare.XXXXXX")
container=
cleanup() {
    if [[ -n "$container" ]]; then docker rm "$container" >/dev/null; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -f $metamod || -n ${CS16_PATCHED_METAMOD:-} ]]; then
    python3 - "$metamod" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

path = Path(sys.argv[1])
if not path.is_file():
    sys.exit('Provide the patched Metamod binary with ops/fetch-plugins.sh or CS16_PATCHED_METAMOD.')
if sha256(path.read_bytes()).hexdigest() != 'e4d6d03c05c06b72c9b239a6d3efefd94536c1ef52dc11d4ef84f9db7ba9b28c':
    sys.exit('Patched Metamod SHA-256 differs from the verified staging release.')
PY
else
    docker buildx build --platform linux/amd64 -f "$repo/scripts/Dockerfile.metamod" \
        --output "type=local,dest=$work/rebuilt" "$repo/runtime"
    metamod=$work/rebuilt/metamod_i386.so
fi

if ! docker image inspect "$engine" >/dev/null 2>&1; then
    docker pull --platform linux/386 "$engine"
fi
asset_version=$(python3 - "$engine" "$repo/scripts/game-assets.py" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

print(sha256(sys.argv[1].encode() + Path(sys.argv[2]).read_bytes()).hexdigest())
PY
)
if [[ ! -s $artifacts/game-assets/manifest.json || ! -s $artifacts/stock-maps.txt ||
      ! -s $artifacts/asset-version || $(cat "$artifacts/asset-version") != "$asset_version" ]]; then
    container=$(docker create --platform linux/386 "$engine")
    docker cp "$container:/xashds/public/gamefiles.zip" "$work/gamefiles.zip"
    docker rm "$container" >/dev/null
    container=
    python3 -B "$repo/scripts/game-assets.py" "$work/gamefiles.zip" "$work/game-assets"
    chmod 755 "$work/game-assets" "$work/game-assets/files"
    docker run --rm --platform linux/386 --entrypoint /bin/sh "$engine" \
        -ec 'sha256sum cstrike/maps/*.bsp' >"$work/engine-maps.txt"
    python3 - "$work" <<'PY'
import json
from pathlib import Path
import sys

work = Path(sys.argv[1])
manifest = json.loads((work / 'game-assets/manifest.json').read_text())
engine_maps = {}
for line in (work / 'engine-maps.txt').read_text().splitlines():
    checksum, name = line.split()
    engine_maps[Path(name).stem] = checksum
verified = []
for name, checksum in sorted(engine_maps.items()):
    wanted = f'cstrike/maps/{name}.bsp'
    if any(entry['path'] == wanted and entry['sha256'] == checksum for entry in manifest['maps'].get(name, [])):
        verified.append(name)
    else:
        print(f'Skipped stock map without matching client BSP: {name}', file=sys.stderr)
if 'de_dust2' not in verified:
    sys.exit('The initial room requires matching de_dust2 client and server BSP files.')
(work / 'stock-maps.txt').write_text(''.join(f'{name}\n' for name in verified))
print(f'Verified matching client/server BSP checksums for {len(verified)} maps.')
PY
    chmod 644 "$work/stock-maps.txt"
    if [[ -e "$artifacts/game-assets" ]]; then
        mv "$artifacts/game-assets" "$work/previous-assets"
    fi
    if ! mv "$work/game-assets" "$artifacts/game-assets"; then
        if [[ -e "$work/previous-assets" ]]; then mv "$work/previous-assets" "$artifacts/game-assets"; fi
        exit 1
    fi
    mv "$work/stock-maps.txt" "$artifacts/stock-maps.txt"
    printf '%s\n' "$asset_version" >"$work/asset-version"
    mv "$work/asset-version" "$artifacts/asset-version"
fi

"$repo/runtime/fetch-deps.sh" "$work/deps"
cp "$metamod" "$work/deps/metamod_i386.so"
docker buildx build --platform linux/386 -f "$repo/engine/Dockerfile" \
    --output "type=local,dest=$work/engine" "$repo"
docker build --platform linux/386 --build-context "engine=$work/engine" \
    --build-context "deps=$work/deps" -t "$room_image" "$repo/runtime"
