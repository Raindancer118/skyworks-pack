#!/usr/bin/env python3
"""Resolves pack.json against Modrinth and writes dist/<name>-<version>.mrpack (importable by Prism, Modrinth App, packwiz-less)."""
import datetime, hashlib, json, sys, urllib.parse, urllib.request, uuid, zipfile
from pathlib import Path

ROOT = Path(__file__).parent
EXTRA_INDEX = "curseforge-only.json"
API = "https://api.modrinth.com/v2"


def get(path, **params):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": "modpack-builder/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def pick_version(project, mc):
    versions = get(f"/project/{project}/version", loaders=json.dumps(["neoforge"]), game_versions=json.dumps([mc]))
    if not versions:
        raise SystemExit(f"{project}: no NeoForge {mc} version")
    for kind in ("release", "beta", "alpha"):
        for v in versions:
            if v["version_type"] == kind:
                return v


def resolve(slugs, mc, pins, exclude=()):
    chosen, order = {}, []

    def add(ref, requested):
        proj = get(f"/project/{ref}")
        if proj["id"] in chosen or proj["slug"] in exclude:
            return
        v = get(f"/version/{pins[proj['slug']]}") if proj["slug"] in pins else pick_version(proj["id"], mc)
        chosen[proj["id"]] = {"slug": proj["slug"], "version": v, "env": (proj["client_side"], proj["server_side"]), "requested": requested}
        order.append(proj["id"])
        for d in v["dependencies"]:
            if d["dependency_type"] == "required" and d.get("project_id"):
                add(d["project_id"], False)

    for s in slugs:
        add(s, True)
    return [chosen[i] for i in order]


def index_entry(item):
    f = next((f for f in item["version"]["files"] if f["primary"]), item["version"]["files"][0])
    client, server = item["env"]
    # Modrinth calls Lithostitched server-only, but Terralith needs it on the client too, so never drop a dependency there.
    env = {"client": "unsupported" if client == "unsupported" and item["requested"] else "required",
           "server": "unsupported" if server == "unsupported" else ("required" if server == "required" else "optional")}
    return {"path": f"mods/{f['filename']}", "hashes": {"sha1": f["hashes"]["sha1"], "sha512": f["hashes"]["sha512"]},
            "env": env, "downloads": [f["url"]], "fileSize": f["size"]}


def fetch_github(mod):
    """Downloads a GitHub release file and checks it against the sha256 in pack.json."""
    url = f"https://github.com/{mod['repo']}/releases/download/{mod['tag']}/{mod['file']}"
    req = urllib.request.Request(url, headers={"User-Agent": "modpack-builder/1.0"})
    data = urllib.request.urlopen(req, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != mod["sha256"]:
        raise SystemExit(f"{mod['file']}: sha256 differs from pack.json")
    return url, data


def github_entry(mod, url, data):
    """Index entry for a mod that is not on Modrinth."""
    return {"path": f"mods/{mod['file']}", "hashes": {a: hashlib.new(a, data).hexdigest() for a in ("sha1", "sha512")},
            "env": {"client": "required", "server": mod.get("server", "required")}, "downloads": [url], "fileSize": len(data)}


def curseforge_url(file_id, name):
    return f"https://edge.forgecdn.net/files/{file_id // 1000}/{file_id % 1000}/{urllib.parse.quote(name)}"


def curseforge_entry(mod):
    """Index entry for a mod that is only on CurseForge and may not be mirrored."""
    url = curseforge_url(mod["fileId"], mod["file"])
    return {"path": f"mods/{mod['file']}", "hashes": {"sha1": mod["sha1"], "sha512": mod["sha512"]},
            "env": {"client": "required", "server": "required"}, "downloads": [url], "fileSize": mod["size"]}


def write_overrides(z):
    for p in sorted((ROOT / "overrides").rglob("*")):
        if p.is_file():
            z.write(p, "overrides/" + p.relative_to(ROOT / "overrides").as_posix())


def write_mrpack(out, spec, files):
    """Launchers reject CurseForge links in the index, so those mods go into EXTRA_INDEX, which only install.sh/.ps1 and the tests read."""
    index = {"formatVersion": 1, "game": "minecraft", "versionId": spec["version"], "name": spec["name"], "summary": spec["summary"],
             "files": files, "dependencies": {"minecraft": spec["minecraft"], "neoforge": spec["neoforge"]}}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(index, indent=1))
        z.writestr(EXTRA_INDEX, json.dumps({"files": [curseforge_entry(m) for m in spec.get("curseforge-only", [])]}, indent=1))
        write_overrides(z)


def norisk_mod(spec, name, version, source):
    # updates off: the launcher would otherwise replace pinned versions such as Sodium
    return {"id": str(uuid.uuid4()), "source": source, "enabled": True, "display_name": name, "version": version,
            "game_versions": [spec["minecraft"]], "mod_loaders": ["neoforge"], "updates_enabled": False}


def norisk_curseforge(project, file_id, name, sha1):
    return {"type": "curse_forge", "project_id": str(project), "file_id": str(file_id), "file_name": name,
            "download_url": curseforge_url(file_id, name), "file_hash_sha1": sha1}


def write_noriskpack(out, spec, items, jars, curseforge_lock):
    """Profile for the NoRisk launcher, which may link to CurseForge. jars: [(github entry of pack.json, bytes)]."""
    mods, bundled = [], []
    for i in items:
        if i["env"][0] == "unsupported" and i["requested"]:
            continue
        v = i["version"]
        f = next((f for f in v["files"] if f["primary"]), v["files"][0])
        mods.append(norisk_mod(spec, i["slug"], v["version_number"], {
            "type": "modrinth", "project_id": v["project_id"], "version_id": v["id"], "file_name": f["filename"],
            "download_url": f["url"], "file_hash_sha1": f["hashes"]["sha1"]}))
    for mod, data in jars:
        sha1 = hashlib.sha1(data).hexdigest()
        if mod.get("bundle"):
            bundled.append((mod["file"], data))
        elif sha1 in curseforge_lock:
            mods.append(norisk_mod(spec, mod["id"], None, norisk_curseforge(*curseforge_lock[sha1]["ids"], mod["file"], sha1)))
        else:
            raise SystemExit(f"{mod['file']}: not in curseforge.lock.json, run curseforge.py first")
    for mod in spec.get("curseforge-only", []):
        mods.append(norisk_mod(spec, mod["id"], None, norisk_curseforge(mod["project"], mod["fileId"], mod["file"], mod["sha1"])))
    profile = {"id": str(uuid.uuid4()), "name": spec["name"], "path": "", "game_version": spec["minecraft"], "loader": "neoforge",
               "loader_version": spec["neoforge"], "created": datetime.datetime.now(datetime.timezone.utc).isoformat(), "state": "not_installed",
               "settings": {"memory": spec.get("memory", {"min": 1024, "max": 6144})}, "mods": mods, "selected_norisk_pack_id": "norisk-prod",
               "description": spec["summary"]}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("profile.json", json.dumps(profile, indent=1))
        write_overrides(z)
        for name, data in bundled:
            z.writestr("overrides/mods/" + name, data)


def read_mrpack(path):
    """The index with the CurseForge-only mods added to its files."""
    with zipfile.ZipFile(path) as z:
        index = json.loads(z.read("modrinth.index.json"))
        if EXTRA_INDEX in z.namelist():
            index["files"] += json.loads(z.read(EXTRA_INDEX))["files"]
    return index


def load(update=False):
    """Reads pack.json and resolves it on Modrinth (honouring pack.lock.json unless update)."""
    spec = json.loads((ROOT / "pack.json").read_text())
    lock_path = ROOT / "pack.lock.json"
    pins = json.loads(lock_path.read_text()) if not update and lock_path.exists() else {}
    pins |= spec.get("pins", {})
    slugs = [s for group in spec["mods"].values() for s in group]
    return spec, resolve(slugs, spec["minecraft"], pins, spec.get("exclude", ()))


def main():
    lock_path = ROOT / "pack.lock.json"
    spec, items = load("--update" in sys.argv)
    lock_path.write_text(json.dumps({i["slug"]: i["version"]["id"] for i in items}, indent=1, sort_keys=True) + "\n")
    fetched = [(m, *fetch_github(m)) for m in spec.get("github", [])]
    external = [github_entry(*f) for f in fetched]
    out = ROOT / "dist" / f"{spec['name'].replace(' ', '-').replace(chr(39), '')}-{spec['version']}.mrpack"
    out.parent.mkdir(exist_ok=True)
    write_mrpack(out, spec, [index_entry(i) for i in items] + external)
    cf_lock = json.loads((ROOT / "curseforge.lock.json").read_text())
    write_noriskpack(out.with_suffix(".noriskpack"), spec, items, [(m, data) for m, _, data in fetched], cf_lock)
    if manual := [m["file"] for m in spec.get("curseforge-only", [])]:
        print("  only on CurseForge, not in the .mrpack index:", ", ".join(manual))
    print(f"{out.name}: {len(items) + len(external)} mods ({sum(i['requested'] for i in items)} chosen, {len(external)} from GitHub, {sum(not i['requested'] for i in items)} dependencies)")
    for i in items:
        if not i["requested"]:
            print("  dep:", i["slug"])


if __name__ == "__main__":
    main()
