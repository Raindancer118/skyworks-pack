# Rain's Skyworks

Create factories plus Create Aeronautics airships for a small group. NeoForge 1.21.1, Java 21. Mods are hand-picked; only required libraries are added on top.

- `pack.json` is the mod list. `python3 build.py` resolves it on Modrinth (pins in `pack.lock.json`, `--update` re-resolves) and writes `dist/*.mrpack`.
- `python3 tests/startup.py` checks hashes, viruses and dependency problems, then boots a throwaway server. Set `HEAP` to change its memory limit.
- `undeclared-libraries`: Railways Navigator needs DragonLib, DragonLib needs Architectury. Neither says so on Modrinth.
- `pins`: newer Sodium releases reject the Veil version bundled with Sable.
- `github`: mods that are not on Modrinth, checked against their sha256. SlimeKnights has no Tinkers' Construct for 1.21.1, so the pack uses the unofficial port Neo Tinkers' with the Neo Mantle version its release notes name.
- `exclude`: Modrinth lists Iris (via `iris-flw-compat`) as required for Deep Seas, but the jar does not declare it. Aeronautics also renders wrong with shader packs.
- Server: give Simple Voice Chat its own UDP port. On the game port it fails to bind and stops the server.
