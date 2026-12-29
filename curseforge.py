#!/usr/bin/env python3
"""Builds dist/<name>-<version>-curseforge.zip (manifest.json + overrides) and optionally uploads it.

Needs CURSEFORGE_API_KEY (console.curseforge.com) to look up mods, unless curseforge.lock.json already covers them.
Upload needs CURSEFORGE_TOKEN (author API token) and CURSEFORGE_PROJECT_ID.
"""
import hashlib, json, os, sys, time, urllib.error, urllib.request, zipfile
from pathlib import Path

import build

ROOT = build.ROOT
LOCK = ROOT / "curseforge.lock.json"
API = "https://api.curseforge.com/v1"
GAME_MINECRAFT = 432
LOADER_NEOFORGE = 6
# Upload API ids (https://minecraft.curseforge.com/api/game/versions): Minecraft 1.21.1, NeoForge. Java 21 is rejected for modpacks.
UPLOAD_VERSIONS = [11779, 10150]


def murmur2(data: bytes) -> int:
    """CurseForge's file fingerprint: MurmurHash2 (seed 1) over the file without tab, CR, LF and space."""
    data = bytes(b for b in data if b not in (9, 10, 13, 32))
    m, n = 0x5BD1E995, len(data)
    h = (1 ^ n) & 0xFFFFFFFF
    i = 0
    while n - i >= 4:
        k = int.from_bytes(data[i:i + 4], "little")
        k = (k * m) & 0xFFFFFFFF
        k ^= k >> 24
        k = (k * m) & 0xFFFFFFFF
        h = ((h * m) & 0xFFFFFFFF) ^ k
        i += 4
    rest = n - i
    if rest >= 3:
        h ^= data[i + 2] << 16
    if rest >= 2:
        h ^= data[i + 1] << 8
    if rest >= 1:
        h ^= data[i]
        h = (h * m) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * m) & 0xFFFFFFFF
    h ^= h >> 15
    return h


def manifest(spec, files):
    return {"minecraft": {"version": spec["minecraft"], "modLoaders": [{"id": f"neoforge-{spec['neoforge']}", "primary": True}]},
            "manifestType": "minecraftModpack", "manifestVersion": 1, "name": spec["name"], "version": spec["version"],
            "author": "Raindancer118",
            "files": [{"projectID": p, "fileID": f, "required": True} for p, f in dict.fromkeys(files)], "overrides": "overrides"}


def split_omitted(spec, slugs):
    """Mods that CurseForge cannot serve are listed under curseforge.omit in pack.json; a typo there must not pass silently."""
    omit = spec.get("curseforge", {}).get("omit", [])
    unknown = [o for o in omit if o not in slugs]
    if unknown:
        raise SystemExit(f"curseforge.omit names mods that are not in the pack: {unknown}")
    return [s for s in slugs if s not in omit], [s for s in slugs if s in omit]


def api(method, path, body=None):
    key = os.environ.get("CURSEFORGE_API_KEY")
    if not key:
        raise SystemExit("CURSEFORGE_API_KEY is not set and curseforge.lock.json does not cover every mod")
    for attempt in range(8):  # a fresh key is rejected by some edge nodes for a while
        req = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"x-api-key": key, "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "modpack-builder/1.0"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=60))["data"]
        except urllib.error.HTTPError as e:
            if e.code != 403 or attempt == 7:
                raise
            time.sleep(4)


def lookup(fingerprints):
    """fingerprint -> (projectID, fileID) for files CurseForge knows byte for byte."""
    found = api("POST", f"/fingerprints/{GAME_MINECRAFT}", {"fingerprints": list(fingerprints)})["exactMatches"]
    return {m["file"]["fileFingerprint"]: (m["id"], m["file"]["id"]) for m in found}


def lookup_by_name(project, filename, mc):
    """Same release, different bytes (some authors upload separate builds): match the project's file list by name."""
    files = api("GET", f"/mods/{project}/files?gameVersion={mc}&modLoaderType={LOADER_NEOFORGE}&pageSize=50")
    return next((f["id"] for f in files if f["fileName"] == filename), None)


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "modpack-builder/1.0"})
    return urllib.request.urlopen(req, timeout=120).read()


def collect(spec, items, lock):
    """Returns (files, bundled, missing). lock is keyed by the file's sha1 so a changed version is looked up again."""
    cfg = spec.get("curseforge", {})
    slugs = [i["slug"] for i in items]
    wanted, omitted = split_omitted(spec, slugs)
    files, bundled, pending = [(m["project"], m["fileId"]) for m in spec.get("curseforge-only", [])], [], []
    for it in items:
        if it["slug"] not in wanted:
            continue
        f = next((f for f in it["version"]["files"] if f["primary"]), it["version"]["files"][0])
        sha1 = f["hashes"]["sha1"]
        if sha1 in lock:
            files.append(tuple(lock[sha1]["ids"]))
        else:
            pending.append((it["slug"], f, sha1))
    for mod in spec.get("github", []):
        _, data = build.fetch_github(mod)
        sha1 = hashlib.sha1(data).hexdigest()
        if mod.get("bundle"):
            bundled.append((f"mods/{mod['file']}", data))
        elif sha1 in lock:
            files.append(tuple(lock[sha1]["ids"]))
        else:
            pending.append((mod.get("id") or mod["repo"], {"filename": mod["file"], "data": data}, sha1))
    missing = []
    if pending:
        prints = {}
        for slug, f, sha1 in pending:
            data = f["data"] if "data" in f else download(f["url"])
            if "data" not in f and hashlib.sha1(data).hexdigest() != sha1:
                raise SystemExit(f"{f['filename']}: sha1 differs from Modrinth")
            prints[murmur2(data)] = (slug, f["filename"], sha1)
        hits = lookup(prints)
        for fp, (slug, filename, sha1) in prints.items():
            ids = hits.get(fp)
            if not ids and slug in cfg.get("projects", {}):
                pid = cfg["projects"][slug]
                fid = lookup_by_name(pid, filename, spec["minecraft"])
                ids = (pid, fid) if fid else None
            if not ids:
                missing.append(slug)
                continue
            lock[sha1] = {"slug": slug, "file": filename, "ids": list(ids)}
            files.append(ids)
    return files, bundled, missing, omitted


def build_zip(spec, files, bundled):
    out = ROOT / "dist" / f"{spec['name'].replace(' ', '-').replace(chr(39), '')}-{spec['version']}-curseforge.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(spec, files), indent=1))
        for p in sorted((ROOT / "overrides").rglob("*")):
            if p.is_file():
                z.write(p, "overrides/" + p.relative_to(ROOT / "overrides").as_posix())
        for path, data in bundled:
            z.writestr("overrides/" + path, data)
    return out


def build_full(spec, items):
    """Self-contained zip: every jar inside overrides/mods, no CurseForge links (manifest.files is empty)."""
    jars = []
    for it in items:
        f = next((f for f in it["version"]["files"] if f["primary"]), it["version"]["files"][0])
        data = download(f["url"])
        if hashlib.sha1(data).hexdigest() != f["hashes"]["sha1"]:
            raise SystemExit(f"{f['filename']}: sha1 differs from Modrinth")
        jars.append((f"mods/{f['filename']}", data))
    jars += [(f"mods/{m['file']}", build.fetch_github(m)[1]) for m in spec.get("github", [])]
    for m in spec.get("curseforge-only", []):
        data = download(build.curseforge_entry(m)["downloads"][0])
        if hashlib.sha512(data).hexdigest() != m["sha512"]:
            raise SystemExit(f"{m['file']}: sha512 differs from pack.json")
        jars.append((f"mods/{m['file']}", data))
    out = ROOT / "dist" / f"{spec['name'].replace(' ', '-').replace(chr(39), '')}-{spec['version']}-full.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(spec, []), indent=1))
        for p in sorted((ROOT / "overrides").rglob("*")):
            if p.is_file():
                z.write(p, "overrides/" + p.relative_to(ROOT / "overrides").as_posix())
        for path, data in jars:
            z.writestr("overrides/" + path, data)
    return out, len(jars)


def changelog(spec, omitted):
    text = f"Rain's Skyworks {spec['version']}. NeoForge {spec['neoforge']}, Minecraft {spec['minecraft']}, Java 21."
    if omitted:
        text += " Not on CurseForge, so not part of this download: " + ", ".join(omitted) + ". The Modrinth/GitHub release (.mrpack) has them."
    return text


def upload(path, spec, omitted):
    token, project = os.environ["CURSEFORGE_TOKEN"], os.environ["CURSEFORGE_PROJECT_ID"]
    meta = {"changelog": changelog(spec, omitted), "changelogType": "text", "displayName": f"{spec['name']} {spec['version']}",
            "gameVersions": UPLOAD_VERSIONS, "releaseType": "beta"}
    boundary = hashlib.sha1(os.urandom(16)).hexdigest()
    parts = (("metadata", None, "application/json", json.dumps(meta).encode()), ("file", path.name, "application/zip", path.read_bytes()))
    body = b"".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'.encode() + (f'; filename="{filename}"'.encode() if filename else b"")
        + f"\r\nContent-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n" for name, filename, ctype, data in parts) + f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"https://minecraft.curseforge.com/api/projects/{project}/upload-file", body,
                                 headers={"X-Api-Token": token, "Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "modpack-builder/1.0"})
    print("uploaded, file id", json.load(urllib.request.urlopen(req, timeout=300))["id"])


def main():
    spec, items = build.load()
    if "--full" in sys.argv:
        out, n = build_full(spec, items)
        print(f"{out.name}: {n} jars, {out.stat().st_size // 2**20} MiB")
        return
    lock = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    files, bundled, missing, omitted = collect(spec, items, lock)
    if missing:
        raise SystemExit(f"not found on CurseForge (add to curseforge.omit in pack.json, or fix): {missing}")
    LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n")
    out = build_zip(spec, files, bundled)
    print(f"{out.name}: {len(set(files))} mods linked, {len(bundled)} bundled, {len(omitted)} omitted {omitted}")
    if "--upload" in sys.argv:
        upload(out, spec, omitted)


if __name__ == "__main__":
    main()
