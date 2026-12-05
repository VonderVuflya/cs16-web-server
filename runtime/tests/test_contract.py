import os
from pathlib import Path
import struct
import tempfile
import unittest

from supervisor import Desired, command, stage_maps, wake_requested


class ContractTest(unittest.TestCase):
    def test_fifo_rejects_compound_commands_and_paths(self):
        for line in [
            b"status; quit", b"status\rquit", b"changelevel ../de_dust2",
            b'sv_password "hello"; quit', b"exec server.cfg",
            b"kick player", b"mp_friendlyfire 2", b"sv_gravity 2147483648",
        ]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                command(line)
        self.assertEqual(command(b"kick #218"), "kick #218")
        self.assertEqual(command(b"bot_add ct"), "yb add_ct")
        self.assertEqual(command(b'sv_password ""'), 'sv_password ""')

    def test_private_password_requires_safe_token(self):
        raw = dict(running=True, map="de_dust2", mode="classic", port=28000)
        with self.assertRaises(ValueError):
            Desired.parse({**raw, "settings": {"private": True}})
        with self.assertRaises(ValueError):
            Desired.parse({**raw, "password": 'bad";quit'})
        desired = Desired.parse({**raw, "password": "good-token", "settings": {"private": True}})
        self.assertTrue(desired.settings["private"])
        self.assertIn('sv_password "good-token"', desired.settings_commands())

    def test_only_a_new_play_request_wakes_an_idle_room(self):
        raw = dict(running=True, map="de_dust2", mode="classic", port=28000, wakeAt=5)
        self.assertFalse(wake_requested(Desired.parse({**raw, "mode": "zombie"}), {"wakeAt": 5}))
        self.assertTrue(wake_requested(Desired.parse({**raw, "wakeAt": 6}), {"wakeAt": 5}))
        self.assertFalse(wake_requested(Desired.parse({**raw, "running": False}), {"wakeAt": 4}))

    def test_staged_maps_skip_symlinks_and_truncated_bsp(self):
        with tempfile.TemporaryDirectory() as root:
            source, target = Path(root) / "maps", Path(root) / "staged"
            source.mkdir()
            target.mkdir()
            header = struct.pack("<31i", 30, 124, 4, *([0] * 28))
            (source / "cs_valid.bsp").write_bytes(header + b"{}\0\0")
            (source / "cs_short.bsp").write_bytes(header)
            os.symlink(source / "cs_valid.bsp", source / "cs_link.bsp")
            stage_maps(source, target)
            self.assertEqual([p.name for p in target.iterdir()], ["cs_valid.bsp"])


if __name__ == "__main__":
    unittest.main()
