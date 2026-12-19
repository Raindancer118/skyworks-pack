#!/usr/bin/env python3
"""Resolves pack.json against Modrinth and writes dist/<name>-<version>.mrpack (importable by Prism, Modrinth App, packwiz-less)."""
import hashlib, json, sys, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).parent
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


def github_entry(mod):
    """Index entry for a mod that is not on Modrinth."""
    url, data = fetch_github(mod)
    return {"path": f"mods/{mod['file']}", "hashes": {a: hashlib.new(a, data).hexdigest() for a in ("sha1", "sha512")},
            "env": {"client": "required", "server": mod.get("server", "required")}, "downloads": [url], "fileSize": len(data)}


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
    external = [github_entry(m) for m in spec.get("github", [])]
    index = {"formatVersion": 1, "game": "minecraft", "versionId": spec["version"], "name": spec["name"], "summary": spec["summary"],
             "files": [index_entry(i) for i in items] + external, "dependencies": {"minecraft": spec["minecraft"], "neoforge": spec["neoforge"]}}
    out = ROOT / "dist" / f"{spec['name'].replace(' ', '-').replace(chr(39), '')}-{spec['version']}.mrpack"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(index, indent=1))
        for p in sorted((ROOT / "overrides").rglob("*")):
            if p.is_file():
                z.write(p, "overrides/" + p.relative_to(ROOT / "overrides").as_posix())
    print(f"{out.name}: {len(items) + len(external)} mods ({sum(i['requested'] for i in items)} chosen, {len(external)} from GitHub, {sum(not i['requested'] for i in items)} dependencies)")
    for i in items:
        if not i["requested"]:
            print("  dep:", i["slug"])


if __name__ == "__main__":
    main()
