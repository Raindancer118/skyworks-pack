"""An .mrpack may only link to Modrinth/GitHub/GitLab, so CurseForge-only mods go into a separate list for install.sh and the tests."""
import hashlib, json, sys, tempfile, unittest, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build
import curseforge as cf

MOD = {"id": "let-it-walk", "project": 1780503, "fileId": 9867986, "file": "let_it_walk-1.0.0.jar", "size": 5, "sha1": "aa", "sha512": "bb"}
SPEC = {"name": "Rain's Skyworks", "version": "1.2.3", "summary": "s", "minecraft": "1.21.1", "neoforge": "21.1.268", "curseforge-only": [MOD]}


class CurseForgeOnly(unittest.TestCase):
    def test_download_url_splits_the_file_id(self):
        self.assertEqual("https://edge.forgecdn.net/files/9867/986/let_it_walk-1.0.0.jar", build.curseforge_entry(MOD)["downloads"][0])
        # CurseForge drops leading zeros in the second part and needs + escaped
        entry = build.curseforge_entry(MOD | {"fileId": 9481043, "file": "a+b.jar"})
        self.assertEqual("https://edge.forgecdn.net/files/9481/43/a%2Bb.jar", entry["downloads"][0])

    def test_mrpack_index_never_links_to_curseforge(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "p.mrpack"
            build.write_mrpack(out, SPEC, [])
            with zipfile.ZipFile(out) as z:
                self.assertNotIn("forgecdn", z.read("modrinth.index.json").decode())
                extra = json.loads(z.read(build.EXTRA_INDEX))["files"]
            self.assertEqual(["mods/let_it_walk-1.0.0.jar"], [f["path"] for f in extra])
            self.assertEqual(extra, build.read_mrpack(out)["files"])

    def test_curseforge_pack_links_it_without_a_lookup(self):
        files, _, missing, _ = cf.collect(SPEC, [], {})
        self.assertEqual(([(1780503, 9867986)], []), (files, missing))


class NoRiskPack(unittest.TestCase):
    """Field names follow Profile/ModSource in NoRiskClient/noriskclient-launcher (src-tauri/src/state/profile_state.rs)."""
    modrinth = {"slug": "sodium", "env": ("required", "unsupported"), "requested": True, "version": {
        "id": "ver", "project_id": "proj", "version_number": "0.8.13", "name": "Sodium 0.8.13",
        "files": [{"primary": True, "filename": "sodium.jar", "url": "https://cdn.modrinth.com/x/sodium.jar", "size": 1, "hashes": {"sha1": "cc", "sha512": "dd"}}]}}

    def pack(self, lock=None):
        jars = [({"id": "known", "file": "known.jar"}, b"known"), ({"id": "own", "file": "own.jar", "bundle": True}, b"own")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "p.noriskpack"
            build.write_noriskpack(out, SPEC, [self.modrinth], jars, lock or {hashlib.sha1(b"known").hexdigest(): {"ids": [7, 9709227]}})
            with zipfile.ZipFile(out) as z:
                return json.loads(z.read("profile.json")), {n: z.read(n) for n in z.namelist()}

    def test_profile_header(self):
        profile, _ = self.pack()
        self.assertEqual(("1.21.1", "neoforge", "21.1.268"), (profile["game_version"], profile["loader"], profile["loader_version"]))

    def test_every_linked_mod_has_a_hash_and_an_allowed_host(self):
        # the launcher drops mods whose host does not belong to the named platform
        profile, _ = self.pack()
        hosts = {"modrinth": "https://cdn.modrinth.com/", "curse_forge": "https://edge.forgecdn.net/"}
        self.assertEqual(["modrinth", "curse_forge", "curse_forge"], [m["source"]["type"] for m in profile["mods"]])
        for m in profile["mods"]:
            self.assertTrue(m["source"]["download_url"].startswith(hosts[m["source"]["type"]]))
            self.assertTrue(m["source"]["file_hash_sha1"])
            self.assertFalse(m["updates_enabled"])  # an auto-update would break pins such as Sodium

    def test_only_bundled_jars_are_shipped(self):
        _, files = self.pack()
        self.assertEqual({"overrides/mods/own.jar": b"own"}, {n: d for n, d in files.items() if n.endswith(".jar")})

    def test_unlinkable_mod_that_may_not_be_bundled_is_an_error(self):
        with self.assertRaises(SystemExit):
            self.pack(lock={"other": {"ids": [1, 2]}})


if __name__ == "__main__":
    unittest.main()
