# Building the pack

- `pack.json` is the mod list. `python3 build.py` resolves it on Modrinth (pins in `pack.lock.json`, `--update` re-resolves) and writes `dist/*.mrpack`.
- `python3 tests/startup.py` checks hashes, viruses and dependency problems, then boots a throwaway server. Set `HEAP` to change its memory limit.
- `undeclared-libraries`: Railways Navigator needs DragonLib, DragonLib needs Architectury. Neither says so on Modrinth.
- `pins`: newer Sodium releases reject the Veil version bundled with Sable.
- `github`: mods that are not on Modrinth, checked against their sha256. SlimeKnights has no Tinkers' Construct for 1.21.1, so the pack uses the unofficial port Neo Tinkers' with the Neo Mantle version its release notes name.
- AeroPortals is only on CurseForge, which an .mrpack may not link to. An unmodified copy is in this repo's `mods` release; its licence allows that with the notice in the release text.
- `overrides/config/aeroportals-server.toml` turns on jumps with a nether portal built into the ship. On a server, copy it to `config/` by hand.
- `norisk-fix/` is our own client mod against flicker with the NoRisk Client and Distant Horizons. `norisk-fix/build.sh` builds it; upload the jar to the `mods` release and put its sha256 in `pack.json`.
- `overrides/config/fml.toml` makes Enchantment Industry load after Create. Without it the game sometimes fails to start with `unbound value create:sand_paper`. On a server, copy it by hand too. The same file drops Create Ballast's NeoForge dependency: every build stops at 21.1.227 and the pack is newer.
- `exclude`: Modrinth lists Iris (via `iris-flw-compat`) as required for Deep Seas, but the jar does not declare it. Aeronautics also renders wrong with shader packs.
- Server: give Simple Voice Chat its own UDP port. On the game port it fails to bind and stops the server.
- `python3 readme.py` builds `README.md` and `cards/` from `cards.json`. It stops if a mod in the pack has no card.
- `python3 curseforge.py` builds `dist/*-curseforge.zip` (manifest.json with CurseForge ids). Mods are matched by file fingerprint (the CurseForge search endpoint is closed to our key), results are cached in `curseforge.lock.json` by sha1, so only new mods need `CURSEFORGE_API_KEY`. `--upload` publishes it (needs `CURSEFORGE_TOKEN` and `CURSEFORGE_PROJECT_ID`); the tag workflow does that. CurseForge project id 1886961 (author page: https://authors.curseforge.com/#/projects/1886961).
- `curseforge.omit` in `pack.json`: mods that are not on CurseForge and may not be bundled (Aeroworks: resources All Rights Reserved; Sophisticated Backpacks Create Integration: All Rights Reserved, its CurseForge id could not be found). `bundle: true` on a `github` entry puts the jar into the zip's overrides (MIT or our own code only). `curseforge.projects` pins project ids where the CurseForge file has the same name but other bytes than Modrinth's.
- `install.sh` / `install.ps1` read the release's `.mrpack`, download every mod from its original source, check sha512 and copy the configs. The sh version is tested, the PowerShell one is not.
