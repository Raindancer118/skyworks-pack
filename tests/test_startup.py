#!/usr/bin/env python3
"""The dependency check must honour dependencyOverrides removals from overrides/config/fml.toml, as FML does."""
import io, unittest, zipfile

import startup


def jar(mod_id, dep, spec):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("META-INF/neoforge.mods.toml",
                   f'[[mods]]\nmodId="{mod_id}"\nversion="1"\n[[dependencies.{mod_id}]]\nmodId="{dep}"\nversionRange="{spec}"\n')
    buf.seek(0)
    return buf


class DependencyOverrides(unittest.TestCase):
    platform = {"neoforge": "21.1.268"}

    def test_reports_range_without_override(self):
        problems = startup.dependency_problems([jar("a", "neoforge", "[21,21.1.227)")], "SERVER", self.platform, {})
        self.assertEqual(1, len(problems))

    def test_removed_dependency_is_not_reported(self):
        jars = [jar("a", "neoforge", "[21,21.1.227)")]
        self.assertEqual([], startup.dependency_problems(jars, "SERVER", self.platform, {"a": ["-neoforge"]}))

    def test_override_only_applies_to_its_owner(self):
        jars = [jar("b", "neoforge", "[21,21.1.227)")]
        self.assertEqual(1, len(startup.dependency_problems(jars, "SERVER", self.platform, {"a": ["-neoforge"]})))

    def test_newest_of_two_copies_wins(self):
        def lib(version):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="lib"\nversion="{version}"\n')
            buf.seek(0)
            return buf
        for copies in (["13.0.12", "13.0.6"], ["13.0.6", "13.0.12"]):
            jars = [lib(v) for v in copies] + [jar("a", "lib", "[13.0.8,)")]
            self.assertEqual([], startup.dependency_problems(jars, "SERVER", self.platform, {}))


if __name__ == "__main__":
    unittest.main()
