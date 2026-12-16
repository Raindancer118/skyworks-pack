# Rain's Skyworks

Create factories plus Create Aeronautics airships for a small group. NeoForge 1.21.1, Java 21. Mods are hand-picked; only required libraries are added on top.

- `pack.json` is the mod list. `python3 build.py` resolves it on Modrinth (pins in `pack.lock.json`, `--update` re-resolves) and writes `dist/*.mrpack`.
- `python3 tests/startup.py` checks hashes, viruses and missing dependencies, then boots a throwaway server. Set `HEAP` to change its memory limit.
- `undeclared-libraries`: Railways Navigator needs DragonLib, DragonLib needs Architectury. Neither says so on Modrinth.
- Deep Seas pulls in Iris through `iris-flw-compat`. Leave shader packs off, Aeronautics renders wrong with them.
