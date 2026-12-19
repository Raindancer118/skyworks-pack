import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import curseforge as cf


class Murmur2(unittest.TestCase):
    def test_ignores_whitespace_like_curseforge(self):
        self.assertEqual(cf.murmur2(b"ab cd\r\n\tef"), cf.murmur2(b"abcdef"))

    def test_regression_value(self):
        # implementation was checked against 45 jars whose fingerprints the CurseForge API returned
        self.assertEqual(cf.murmur2(b"hello world, this is a test"), 6444153)

    def test_tail_lengths(self):
        self.assertEqual(len({cf.murmur2(b"abcd"[:n]) for n in range(5)}), 5)


class Manifest(unittest.TestCase):
    spec = {"name": "Rain's Skyworks", "version": "1.2.3", "minecraft": "1.21.1", "neoforge": "21.1.268"}

    def test_shape(self):
        m = cf.manifest(self.spec, [(10, 20), (11, 21)])
        self.assertEqual(m["manifestType"], "minecraftModpack")
        self.assertEqual(m["minecraft"], {"version": "1.21.1", "modLoaders": [{"id": "neoforge-21.1.268", "primary": True}]})
        self.assertEqual(m["files"], [{"projectID": 10, "fileID": 20, "required": True}, {"projectID": 11, "fileID": 21, "required": True}])
        self.assertEqual(m["overrides"], "overrides")

    def test_duplicates_collapse(self):
        self.assertEqual(len(cf.manifest(self.spec, [(1, 2), (1, 2)])["files"]), 1)


class Plan(unittest.TestCase):
    def test_unresolved_mod_is_reported_not_dropped_silently(self):
        spec = {"curseforge": {"omit": ["a"]}}
        todo, omitted = cf.split_omitted(spec, ["a", "b"])
        self.assertEqual((todo, omitted), (["b"], ["a"]))

    def test_unknown_omit_entry_is_an_error(self):
        with self.assertRaises(SystemExit):
            cf.split_omitted({"curseforge": {"omit": ["typo"]}}, ["b"])


if __name__ == "__main__":
    unittest.main()
