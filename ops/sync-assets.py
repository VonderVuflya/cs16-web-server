#!/usr/bin/env python3
"""Publish room-specific asset manifests and blobs beside the shared store."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


GENERATOR = Path(__file__).resolve().parents[1] / 'scripts/game-assets.py'
MAP_FILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}\.(?:bsp|res)')
CHECKSUM = re.compile(r'[a-f0-9]{64}')


def index_room(stock, root, port, maps):
    with tempfile.TemporaryDirectory(dir=root, prefix='.index-') as scratch:
        build = Path(scratch)
        build_files = build / 'files'
        build_files.mkdir()
        # A read-only or separate stock mount can make hardlinking impossible.
        # Only the temporary index needs these links, and nginx serves stock itself.
        for blob in (stock / 'files').iterdir():
            if CHECKSUM.fullmatch(blob.name) and blob.is_file():
                (build_files / blob.name).symlink_to(blob.absolute())
        subprocess.run(
            [sys.executable, '-B', GENERATOR, stock, build, '--custom-maps', maps], check=True,
        )
        target = root / str(port)
        files = target / 'files'
        files.mkdir(parents=True, exist_ok=True, mode=0o755)
        target.chmod(0o755)
        files.chmod(0o755)
        for blob in build_files.iterdir():
            if not blob.is_symlink() and not (files / blob.name).is_file():
                blob.replace(files / blob.name)
        # A published manifest can only refer to blobs that are already available.
        (build / 'manifest.json').replace(target / 'manifest.json')


def inputs(path):
    if path.is_symlink() or not (path / 'desired.json').is_file():
        return None
    port = json.loads((path / 'desired.json').read_text())['port']
    if type(port) is not int or not 28000 <= port <= 28999:
        return None
    maps = path / 'maps'
    if not maps.is_dir() or maps.is_symlink():
        return port, ()
    versions = []
    for file in sorted(maps.iterdir()):
        if MAP_FILE.fullmatch(file.name) and not file.is_symlink() and file.is_file():
            stat = file.stat()
            versions.append((file.name, stat.st_ino, stat.st_size, stat.st_mtime_ns))
    return port, tuple(versions)


def follow(stock, rooms, assets):
    published = {}
    retry = {}
    while True:
        active = set()
        for room in sorted(rooms.iterdir()):
            try:
                value = inputs(room)
            except (OSError, KeyError, TypeError, ValueError):
                continue
            if value is None:
                continue
            port, versions = value
            active.add(port)
            signature = (room.name, versions)
            if published.get(port) == signature:
                continue
            failure = retry.get(port)
            if failure and failure[0] == signature and time.monotonic() < failure[1]:
                continue
            try:
                if versions:
                    index_room(stock, assets, port, room / 'maps')
                else:
                    (assets / str(port) / 'manifest.json').unlink(missing_ok=True)
                published[port] = signature
                retry.pop(port, None)
            except (OSError, subprocess.CalledProcessError) as error:
                print(f'Could not publish room assets for port {port}: {error}', file=sys.stderr, flush=True)
                retry[port] = (signature, time.monotonic() + 10)
        for port in published.keys() - active:
            (assets / str(port) / 'manifest.json').unlink(missing_ok=True)
            published.pop(port)
            retry.pop(port, None)
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('rooms', type=Path)
    parser.add_argument('assets', type=Path)
    args = parser.parse_args()
    follow(args.stock, args.rooms, args.assets)


if __name__ == '__main__':
    main()
