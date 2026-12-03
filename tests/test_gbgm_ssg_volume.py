import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gbgm_player import GbgmPlayer


class GbgmSsgVolumeTest(unittest.TestCase):
    def setUp(self):
        self.p = GbgmPlayer.__new__(GbgmPlayer)
        self.p.midi = [SimpleNamespace(vol=127) for _ in range(16)]

    def test_level_zero_is_silent(self):
        s = SimpleNamespace(ch=3, level=0)
        self.assertEqual(self.p._ssg_volume(s), 0)

    def test_level_zero_with_cc7_zero_is_silent(self):
        self.p.midi[3].vol = 0
        s = SimpleNamespace(ch=3, level=0)
        self.assertEqual(self.p._ssg_volume(s), 0)

    def test_nonzero_level_still_uses_formula(self):
        s = SimpleNamespace(ch=3, level=127 << 8)
        self.assertGreater(self.p._ssg_volume(s), 0)


if __name__ == "__main__":
    unittest.main()
