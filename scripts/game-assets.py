#!/usr/bin/env python3
"""Index client assets from a game ZIP, extracted tree, or existing asset store."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import sys
import tempfile
import zipfile


MAP_NAME = re.compile(r'[a-z0-9_-]{1,64}\Z')
MAP_BSP = re.compile(r'cstrike/maps/([a-z0-9_-]{1,64})\.bsp\Z')
SHA256 = re.compile(r'[a-f0-9]{64}\Z')
MAX_ASSET_SIZE = 256 * 1024 * 1024
PRIVATE_DIRS = {'addons', 'logs', 'dlls', 'cl_dlls', 'save', 'download', 'downloads'}
PRIVATE_FILES = {'autoexec.cfg', 'banned.cfg', 'listip.cfg', 'server.cfg', 'users.ini'}
NATIVE_FILES = {'.dll', '.exe', '.dylib', '.so', '.pdb'}
SHARED_WADS = {'cached.wad', 'cstrike.wad', 'decals.wad', 'fonts.wad', 'gfx.wad',
               'halflife.wad', 'liquids.wad', 'spraypaint.wad'}
MAP_RESOURCES = ('maps/', 'overviews/', 'gfx/env/')
CAMPAIGN_SOUNDS = {'agrunt', 'apache', 'aslave', 'barnacle', 'barney', 'boid', 'bullchicken',
                   'controller', 'garg', 'gman', 'gonarch', 'hassault', 'headcrab', 'hgrunt',
                   'holo', 'hornet', 'houndeye', 'ichy', 'leech', 'nihilanth', 'roach',
                   'scientist', 'squeek', 'tentacle', 'tride', 'turret', 'zombie'}


def game_path(path):
    parts = path.split('/')
    if len(parts) < 2 or parts[0] not in {'valve', 'cstrike'}:
        return None
    if any(not part or part in {'.', '..'} or any(ord(char) < 32 or char in '\x7f\\:' for char in part)
           for part in parts):
        raise ValueError(f'Unsafe game asset path: {path!r}')
    lower = [part.lower() for part in parts]
    if (PRIVATE_DIRS.intersection(lower[1:-1]) or lower[-1] in PRIVATE_FILES or
            PurePosixPath(lower[-1]).suffix in NATIVE_FILES):
        return None
    return path.lower() if MAP_BSP.fullmatch(path.lower()) else path


def store_file(stream, files):
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(dir=files, delete=False) as output:
        temporary = Path(output.name)
        try:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > MAX_ASSET_SIZE:
                    raise ValueError('Game asset exceeds 256 MiB')
                digest.update(block)
                output.write(block)
            output.close()
            checksum = digest.hexdigest()
            blob = files / checksum
            if not blob.exists():
                temporary.chmod(0o644)
                temporary.replace(blob)
            return {'size': size, 'sha256': checksum}
        finally:
            temporary.unlink(missing_ok=True)


def add_file(entries, path, stream, files):
    entries[path.lower()] = {'path': path, **store_file(stream, files)}


def load_zip(source, entries, files):
    with zipfile.ZipFile(source) as archive:
        for item in sorted(archive.infolist(), key=lambda entry: entry.filename):
            if item.is_dir() or stat.S_ISLNK(item.external_attr >> 16):
                continue
            path = game_path(item.filename)
            if path:
                with archive.open(item) as stream:
                    add_file(entries, path, stream, files)


def load_tree(source, entries, files):
    for folder, dirs, names in os.walk(source):
        dirs[:] = sorted(directory for directory in dirs if directory.lower() not in PRIVATE_DIRS)
        for name in sorted(names):
            item = Path(folder) / name
            path = game_path(item.relative_to(source).as_posix())
            if path and item.is_file() and not item.is_symlink():
                with item.open('rb') as stream:
                    add_file(entries, path, stream, files)


def load_store(source, entries, files):
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1:
        raise ValueError('Unsupported base asset manifest')
    for entry in manifest['shared'] + manifest['resources']:
        path = game_path(entry['path'])
        checksum = entry['sha256']
        if not path or not SHA256.fullmatch(checksum):
            raise ValueError('Invalid entry in base asset store')
        blob = source / 'files' / checksum
        if blob.stat().st_size != entry['size']:
            raise ValueError(f'Incorrect size in base asset store: {path}')
        target = files / checksum
        if not target.exists():
            try:
                os.link(blob, target)
            except OSError:
                shutil.copyfile(blob, target)
        entries[path.lower()] = entry
    return manifest['defaultMap']


def bsp_entities(blob):
    with blob.open('rb') as stream:
        header = stream.read(124)
        if len(header) != 124:
            return b''
        version, offset, length = struct.unpack_from('<iii', header)
        if version not in {29, 30} or offset < 124 or not 0 < length <= 4 * 1024 * 1024:
            return b''
        stream.seek(offset)
        return stream.read(length)


def worldspawn(entities):
    world = re.match(rb'\s*\{((?:[^"}]|"[^"]*")*)\}', entities)
    if world:
        return {key.decode('latin1').lower(): value.decode('latin1')
                for key, value in re.findall(rb'"([^"\r\n]*)"\s*"([^"\r\n]*)"', world[1])}
    return {}


def external_textures(blob):
    with blob.open('rb') as stream:
        header = stream.read(124)
        if len(header) != 124 or struct.unpack_from('<i', header)[0] not in {29, 30}:
            return None
        offset, length = struct.unpack_from('<ii', header, 20)
        if offset < 124 or not 4 <= length <= MAX_ASSET_SIZE or offset + length > blob.stat().st_size:
            return None
        stream.seek(offset)
        count = struct.unpack('<i', stream.read(4))[0]
        if not 0 <= count <= min((length - 4) // 4, 65536):
            return None
        positions = struct.unpack(f'<{count}i', stream.read(count * 4))
        names = set()
        for position in positions:
            if position == -1:
                continue
            if not (4 + count * 4 <= position <= length - 40):
                return None
            stream.seek(offset + position)
            name, *mip_offsets = struct.unpack('<16s8x4I', stream.read(40))
            if not mip_offsets[0]:
                names.add(name.split(b'\0', 1)[0].lower())
        return names


def wad_textures(blob):
    with blob.open('rb') as stream:
        header = stream.read(12)
        if len(header) != 12:
            return None
        magic, count, offset = struct.unpack('<4sii', header)
        if magic not in {b'WAD2', b'WAD3'} or not 0 <= count <= 65536 or not 12 <= offset:
            return None
        if offset + 32 * count > blob.stat().st_size:
            return None
        stream.seek(offset)
        return {stream.read(32)[16:].split(b'\0', 1)[0].lower() for _ in range(count)}


def map_assets(name, entries, files, wad_index, required):
    prefix = f'cstrike/maps/{name}'
    bsp = entries[f'{prefix}.bsp']
    blob = files / bsp['sha256']
    entities = bsp_entities(blob)
    world = worldspawn(entities)
    if required and world.get('classname', '').lower() != 'worldspawn':
        raise ValueError(f'Custom map {name} has no readable GoldSrc worldspawn')
    sky = world.get('skyname', '').strip().lower() or 'desert'
    sky_faces = {f'{sky}{face}' for face in ('bk', 'dn', 'ft', 'lf', 'rt', 'up')}
    selected = set()
    for path in entries:
        item = PurePosixPath(path)
        if (path.startswith(f'{prefix}.') and item.parent.as_posix() == 'cstrike/maps' or
                path.startswith('cstrike/maps/') and item.parent.name == 'graphs' and item.stem == name or
                path.startswith(('cstrike/overviews/', 'valve/overviews/')) and item.stem in {name, f'{name}_radar'} or
                path.startswith(('cstrike/gfx/env/', 'valve/gfx/env/')) and item.stem in sky_faces):
            selected.add(path)

    textures = external_textures(blob)
    for wad in world.get('wad', '').split(';'):
        wad = wad.strip().replace('\\', '/').rsplit('/', 1)[-1].lower()
        for game in ('cstrike', 'valve'):
            path = f'{game}/{wad}'
            if wad in SHARED_WADS or path not in entries:
                continue
            checksum = entries[path]['sha256']
            if checksum not in wad_index:
                wad_index[checksum] = wad_textures(files / checksum)
            names = wad_index[checksum]
            if textures is None or names is None or textures.intersection(names):
                selected.add(path)

    def select_resource(path, explicit=False):
        path = path.replace('\\', '/').lower()
        candidates = [path] if path.startswith(('cstrike/', 'valve/')) else [f'cstrike/{path}', f'valve/{path}']
        found = next((candidate for candidate in candidates if candidate in entries), None)
        if found:
            selected.add(found)
        elif required and explicit:
            raise ValueError(f'Custom map {name} references missing resource {path!r}')

    for token in re.findall(rb'"([^"\r\n]+\.(?:wav|mp3|ogg))"', entities, flags=re.I):
        sound = token.decode('latin1').replace('\\', '/').lower()
        select_resource(sound if sound.startswith(('sound/', 'media/')) else f'sound/{sound}')

    res = entries.get(f'{prefix}.res')
    if res:
        for line in (files / res['sha256']).read_text(encoding='latin1').splitlines():
            path = line.split('//', 1)[0].strip().strip('"')
            if path and path not in {'resources', '{', '}'}:
                select_resource(path, explicit=True)
    return [entries[path] for path in sorted(selected)]


def build(source, output, custom_content, custom_maps, default):
    if source.resolve() == output.resolve():
        raise ValueError('Input and output asset stores must be different directories')
    files = output / 'files'
    files.mkdir(parents=True, exist_ok=True)
    entries = {}
    stock_default = None
    if source.is_file():
        load_zip(source, entries, files)
    elif (source / 'manifest.json').is_file():
        stock_default = load_store(source, entries, files)
    elif source.is_dir():
        load_tree(source, entries, files)
    else:
        raise ValueError(f'Asset source does not exist: {source}')

    original_maps = {path: entry['sha256'] for path, entry in entries.items() if MAP_BSP.fullmatch(path)}
    if custom_content:
        if not custom_content.is_dir():
            raise ValueError(f'Custom content directory does not exist: {custom_content}')
        load_tree(custom_content, entries, files)
    if custom_maps:
        if not custom_maps.is_dir():
            raise ValueError(f'Custom map directory does not exist: {custom_maps}')
        for item in sorted(custom_maps.iterdir()):
            if item.is_file() and not item.is_symlink() and item.suffix.lower() in {'.bsp', '.res'}:
                if not MAP_NAME.fullmatch(item.stem.lower()):
                    raise ValueError(f'Invalid custom map name: {item.name}')
                with item.open('rb') as stream:
                    add_file(entries, f'cstrike/maps/{item.name.lower()}', stream, files)

    maps = {}
    shared = []
    resources = []
    wad_index = {}
    for path, entry in sorted(entries.items()):
        match = MAP_BSP.fullmatch(path)
        if match:
            changed = entry['sha256'] != original_maps.get(path)
            maps[match[1]] = map_assets(match[1], entries, files, wad_index, required=changed)
        game, relative = path.split('/', 1)
        _, _, sound = relative.partition('sound/')
        campaign_asset = game == 'valve' and (relative.startswith('media/') or
                         relative.startswith('sound/') and sound.split('/', 1)[0] in CAMPAIGN_SOUNDS)
        demand_only = (relative.startswith(MAP_RESOURCES) or
                       campaign_asset or
                       relative.endswith('.wad') and relative not in SHARED_WADS)
        entries_for_asset = resources if demand_only else shared
        entries_for_asset.append(entry)
    if not maps:
        raise ValueError('Source contains no Counter-Strike BSP maps')
    default = default or (stock_default if stock_default in maps else None) or ('de_dust2' if 'de_dust2' in maps else min(maps))
    if default not in maps:
        raise ValueError(f'Default map {default!r} is not in the asset store')

    manifest = {'version': 1, 'defaultMap': default, 'shared': shared, 'maps': maps, 'resources': resources}
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(manifest, stream, separators=(',', ':'), ensure_ascii=False)
            stream.write('\n')
            stream.close()
            temporary.chmod(0o644)
            temporary.replace(output / 'manifest.json')
        finally:
            temporary.unlink(missing_ok=True)
    print(f'Indexed {len(shared)} shared files and {len(maps)} maps, default {default}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Original game ZIP, extracted valve/cstrike tree, or base asset store')
    parser.add_argument('output', type=Path, help='Destination game-assets directory')
    parser.add_argument('--custom-content', type=Path, help='Additional valve/cstrike game tree')
    parser.add_argument('--custom-maps', type=Path, help='Flat directory of uploaded BSP and RES files')
    parser.add_argument('--default-map', help='Map used by clients without a map query')
    args = parser.parse_args()
    try:
        build(args.source, args.output, args.custom_content, args.custom_maps, args.default_map)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        sys.exit(f'Asset build failed: {error}')


if __name__ == '__main__':
    main()
