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


class LoadOrder(unittest.TestCase):
    """Add-ons that load in parallel with Create sometimes break its registration, so each needs an order."""
    @staticmethod
    def addon(ordering, kind="required"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("META-INF/neoforge.mods.toml",
                       f'[[mods]]\nmodId="a"\nversion="1"\n[[dependencies.a]]\nmodId="create"\ntype="{kind}"\nversionRange=""\n{ordering}\n')
        buf.seek(0)
        return buf

    def test_unordered_addons_are_reported(self):
        self.assertEqual(["a"], startup.unordered_addons([self.addon("")], {}))
        self.assertEqual(["a"], startup.unordered_addons([self.addon('ordering="NONE"', "optional")], {}))

    def test_declared_or_overridden_order_is_fine(self):
        for ordering in ("AFTER", "BEFORE"):
            self.assertEqual([], startup.unordered_addons([self.addon(f'ordering="{ordering}"')], {}))
        self.assertEqual([], startup.unordered_addons([self.addon("")], {"a": ["+create"]}))

    def test_override_for_a_missing_mod_is_reported(self):
        # FML greets the player with a red warning screen for those
        self.assertEqual(["gone"], startup.unknown_overrides([self.addon("")], {"a": ["+create"], "gone": ["+create"]}))


if __name__ == "__main__":
    unittest.main()
