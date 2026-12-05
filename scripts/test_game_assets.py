import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile


SCRIPT = Path(__file__).with_name('game-assets.py')


def bsp(sky, wads='', textures=(), sound=''):
    entities = f'{{\n"classname" "worldspawn"\n"skyname" "{sky}"\n"wad" "{wads}"\n}}\n'
    if sound:
        entities += f'{{\n"classname" "ambient_generic"\n"message" "{sound}"\n}}\n'
    entities = entities.encode() + b'\0'
    texture_lump = struct.pack('<i', len(textures))
    texture_lump += b''.join(struct.pack('<i', 4 + len(textures) * 4 + index * 40)
                             for index in range(len(textures)))
    texture_lump += b''.join(struct.pack('<16s6I', name, 64, 64, 0, 0, 0, 0) for name in textures)
    header = bytearray(124)
    struct.pack_into('<iii', header, 0, 30, 124, len(entities))
    struct.pack_into('<ii', header, 20, 124 + len(entities), len(texture_lump))
    return bytes(header) + entities + texture_lump


def wad(texture):
    return struct.pack('<4sii', b'WAD3', 1, 12) + struct.pack('<16x16s', texture)


class AssetManifestTests(unittest.TestCase):
    def build(self, source, output, *options):
        subprocess.run([sys.executable, SCRIPT, source, output, *options], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return json.loads((output / 'manifest.json').read_text())

    def test_zip_and_room_overlay(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'gamefiles.zip'
            original = {
                'valve/gfx.wad': b'common',
                'valve/maps/crossfire.bsp': bsp('desert'),
                'cstrike/maps/de_dust2.bsp': bsp('desert'),
                'cstrike/maps/de_other.bsp': bsp('winter', r'D:\editor\used.wad;D:\editor\unused.wad',
                                                 (b'brick',), 'scientist/warning.wav'),
                'cstrike/maps/de_other.res': b'// Comments\n"overviews/room art.bmp"\n',
                'cstrike/used.wad': wad(b'brick'),
                'cstrike/unused.wad': wad(b'metal'),
                'valve/media/Half-Life01.mp3': b'campaign soundtrack',
                'valve/sound/scientist/warning.wav': b'map sound',
                'cstrike/overviews/room art.bmp': b'art',
                'cstrike/gfx/env/desertup.tga': b'desert',
                'cstrike/gfx/env/winterup.tga': b'winter',
                'cstrike/addons/amxmodx/configs/users.ini': b'private server data',
            }
            with zipfile.ZipFile(source, 'w') as archive:
                for path, data in original.items():
                    archive.writestr(path, data)

            base = root / 'base'
            manifest = self.build(source, base)
            self.assertEqual(manifest['defaultMap'], 'de_dust2')
            self.assertEqual([entry['path'] for entry in manifest['shared']], ['valve/gfx.wad'])
            self.assertEqual({entry['path'] for entry in manifest['maps']['de_dust2']}, {
                'cstrike/maps/de_dust2.bsp', 'cstrike/gfx/env/desertup.tga',
            })
            self.assertEqual({entry['path'] for entry in manifest['maps']['de_other']}, {
                'cstrike/maps/de_other.bsp', 'cstrike/maps/de_other.res',
                'cstrike/overviews/room art.bmp', 'cstrike/gfx/env/winterup.tga', 'cstrike/used.wad',
                'valve/sound/scientist/warning.wav',
            })
            self.assertFalse((base / 'files' / hashlib.sha256(b'private server data').hexdigest()).exists())

            custom = root / 'uploads'
            custom.mkdir()
            custom_bsp = bsp('winter') + b'new room map'
            (custom / 'de_custom.bsp').write_bytes(custom_bsp)
            room = root / 'room'
            overlay = self.build(base, room, '--custom-maps', str(custom), '--default-map', 'de_custom')
            self.assertEqual(overlay['defaultMap'], 'de_custom')
            self.assertNotIn('de_custom', manifest['maps'])
            self.assertEqual({entry['path'] for entry in overlay['maps']['de_custom']}, {
                'cstrike/maps/de_custom.bsp', 'cstrike/gfx/env/winterup.tga',
            })
            sha = hashlib.sha256(custom_bsp).hexdigest()
            self.assertEqual((room / 'files' / sha).read_bytes(), custom_bsp)
            existing_sha = manifest['shared'][0]['sha256']
            self.assertEqual((room / 'files' / existing_sha).read_bytes(), b'common')

    def test_build_from_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            maps = root / 'input/cstrike/maps'
            maps.mkdir(parents=True)
            (maps / 'de_only.bsp').write_bytes(bsp('desert'))
            manifest = self.build(root / 'input', root / 'output')
            self.assertEqual(manifest['defaultMap'], 'de_only')


if __name__ == '__main__':
    unittest.main()
