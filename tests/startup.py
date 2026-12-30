#!/usr/bin/env python3
"""Verifies the built pack: hashes, virus scan, declared mod dependencies (client + server), then boots a throwaway server."""
import hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, time, tomllib, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build

JAVA = "/usr/lib/jvm/java-21-openjdk/bin/java"
HEAP = os.environ.get("HEAP", "4G")


def fetch(url, dest, sha512=None):
    req = urllib.request.Request(url, headers={"User-Agent": "modpack-builder/1.0"})
    data = urllib.request.urlopen(req, timeout=60).read()
    if sha512 and hashlib.sha512(data).hexdigest() != sha512:
        raise SystemExit(f"hash mismatch: {dest.name}")
    dest.write_bytes(data)


def scan(paths):
    """Scans only files whose hash has not been scanned clean before; a full scan takes about 10 minutes."""
    cache = ROOT / "dist" / "scanned.json"
    clean = set(json.loads(cache.read_text())) if cache.exists() else set()
    new = {hashlib.sha512(p.read_bytes()).hexdigest(): p for p in paths}
    new = {h: p for h, p in new.items() if h not in clean}
    print(f"virus scan: {len(new)} new files, {len(paths) - len(new)} already clean")
    if not new:
        return
    by_size = sorted(new.values(), key=lambda p: p.stat().st_size)
    parts = [part for i in range(3) if (part := by_size[i::3])]  # each clamscan needs about 1.3 GB for its database
    with ThreadPoolExecutor(3) as pool:
        runs = list(pool.map(lambda part: subprocess.run(["clamscan", "-i", "--max-filesize=500M", "--max-scansize=1000M", *map(str, part)], capture_output=True, text=True), parts))
    for r in runs:
        print("\n".join(l for l in r.stdout.splitlines() if "FOUND" in l or l.startswith(("Scanned files", "Infected files"))))
    if any(r.returncode for r in runs):
        raise SystemExit("virus scan failed: " + "".join(r.stderr for r in runs))
    cache.write_text(json.dumps(sorted(clean | set(new))))


def merge(mods, more):
    """FML loads the newest copy when several jars bring the same mod."""
    for i, v in more.items():
        if i not in mods or version_key(v) > version_key(mods[i]):
            mods[i] = v


def read_mods(source):
    """Returns ({mod id: version}, dependencies as (owner, dep, side, type, range)), including jar-in-jar mods."""
    mods, deps = {}, []
    with zipfile.ZipFile(source) as z:
        names = z.namelist()
        if "META-INF/neoforge.mods.toml" in names:
            t = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            manifest = z.read("META-INF/MANIFEST.MF").decode(errors="ignore") if "META-INF/MANIFEST.MF" in names else ""
            jar_version = next((l.split(":", 1)[1].strip() for l in manifest.splitlines() if l.startswith("Implementation-Version:")), "")
            for m in t.get("mods", []):
                version = str(m.get("version", "")).replace("${file.jarVersion}", jar_version)
                mods.update({i: version for i in [m["modId"], *m.get("provides", [])]})
            for owner, entries in t.get("dependencies", {}).items():
                deps += [(owner, d["modId"], d.get("side", "BOTH").upper(), d.get("type", "required").lower(), d.get("versionRange", "")) for d in entries]
        if "META-INF/jarjar/metadata.json" in names:
            for nested in json.loads(z.read("META-INF/jarjar/metadata.json"))["jars"]:
                m, d = read_mods(io.BytesIO(z.read(nested["path"])))
                merge(mods, m)
                deps += d
    return mods, deps


def version_key(v):
    parts = [(1, int(x), "") if x.isdigit() else (0, 0, x.lower()) for x in re.findall(r"\d+|[a-zA-Z]+", v.split("+")[0])]
    while parts and parts[-1] == (1, 0, ""):
        parts.pop()
    return parts + [(0.5, 0, "")]


def in_range(version, spec):
    """Maven version range; a bare version is only a recommendation and always matches."""
    if not version or not re.search(r"[\[(]", spec):
        return True
    v = version_key(version)
    for lo_inc, body, hi_inc in re.findall(r"([\[(])([^\])]*)([\])])", spec):
        lo, _, hi = body.partition(",")
        hi = hi if "," in body else lo
        lo, hi = lo.strip(), hi.strip()
        if (not lo or v > version_key(lo) or (lo_inc == "[" and v == version_key(lo))) and \
           (not hi or v < version_key(hi) or (hi_inc == "]" and v == version_key(hi))):
            return True
    return False


def fml_overrides():
    """{mod id: ["-dep", "+dep", ...]} from the pack's fml.toml."""
    path = ROOT / "overrides" / "config" / "fml.toml"
    return tomllib.loads(path.read_text()).get("dependencyOverrides", {}) if path.exists() else {}


def unordered_addons(jars, overrides):
    """Mods that may load in parallel with Create. That breaks Create now and then, so fml.toml has to order them."""
    found = set()
    for j in jars:
        with zipfile.ZipFile(j) as z:
            if "META-INF/neoforge.mods.toml" not in z.namelist():
                continue
            t = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
        for owner, entries in t.get("dependencies", {}).items():
            if any(d["modId"] == "create" and d.get("type", "required").lower() in ("required", "optional")
                   and d.get("ordering", "NONE").upper() == "NONE" for d in entries) and "+create" not in overrides.get(owner, []):
                found.add(owner)
    return sorted(found)


def unknown_overrides(jars, overrides):
    """Overrides for mods that are not there. FML shows a red warning screen at every start for those."""
    present = {m for j in jars for m in read_mods(j)[0]}
    return sorted(set(overrides) - present)


def dependency_problems(jars, side, platform, overrides):
    mods, deps = dict(platform), []
    for j in jars:
        m, d = read_mods(j)
        merge(mods, m)
        deps += d
    problems = set()
    for owner, dep, dep_side, kind, spec in deps:
        if dep_side not in ("BOTH", side) or kind not in ("required", "optional", "incompatible"):
            continue
        if f"-{dep}" in overrides.get(owner, []):
            continue
        if dep not in mods:
            if kind == "required" and dep not in ("java", "forge"):
                problems.add(f"{owner} needs {dep} {spec}")
        elif kind == "incompatible":
            if in_range(mods[dep], spec):
                problems.add(f"{owner} is incompatible with {dep} {mods[dep]} {spec}")
        elif dep == "minecraft" and mods[dep] == "1.21.1" and in_range("1.21", spec):
            continue  # NeoForge loads 1.21 mods on 1.21.1
        elif not in_range(mods[dep], spec):
            problems.add(f"{owner} needs {dep} {spec}, pack has {mods[dep]}")
    return sorted(problems)


def lost_overrides(work):
    """Mods silently reset config values they do not accept, so compare after the boot."""
    def missing(want, have):
        return any(missing(v, have.get(k, {})) if isinstance(v, dict) else have.get(k) != v for k, v in want.items())
    root = ROOT / "overrides"
    return [str(p.relative_to(root)) for p in root.rglob("*.toml")
            if missing(tomllib.loads(p.read_text()), tomllib.loads((work / p.relative_to(root)).read_text()))]


def use_voice_port(server, port):
    """On its default port Simple Voice Chat stops the server as soon as a second test runs."""
    config = server / "config" / "voicechat" / "voicechat-server.properties"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f"port={port}\n")


def boot(work, nf):
    subprocess.run([JAVA, f"-Djava.io.tmpdir={work}", "-jar", "installer.jar", "--installServer", str(work)], cwd=work, check=True, capture_output=True, timeout=600)
    shutil.copytree(ROOT / "overrides", work, dirs_exist_ok=True)
    (work / "eula.txt").write_text("eula=true\n")
    (work / "server.properties").write_text("online-mode=false\nserver-ip=127.0.0.1\nlevel-seed=1\nview-distance=8\nsimulation-distance=6\nserver-port=25599\n")
    use_voice_port(work, 25699)
    log, start, peak, ok = work / "out.log", time.time(), 0, False
    with log.open("w") as out:
        p = subprocess.Popen([JAVA, f"-Xmx{HEAP}", f"-Djava.io.tmpdir={work}", f"@libraries/net/neoforged/neoforge/{nf}/unix_args.txt", "nogui"],
                             cwd=work, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, text=True)
        done_at = None
        while p.poll() is None and time.time() - start < 420:
            time.sleep(1)
            status = Path(f"/proc/{p.pid}/status").read_text() if Path(f"/proc/{p.pid}/status").exists() else ""
            peak = max([peak] + [int(l.split()[1]) for l in status.splitlines() if l.startswith("VmHWM")])
            if not done_at and "Done (" in log.read_text(errors="ignore"):
                done_at = time.time()
                print(f"boot: {done_at - start:.0f}s")
            if done_at and time.time() - done_at > 45:
                ok = True
                break
        if p.poll() is None:
            p.stdin.write("stop\n"); p.stdin.flush()
            try: p.wait(90)
            except subprocess.TimeoutExpired: p.kill(); ok = False
    text = log.read_text(errors="ignore")
    (ROOT / "dist" / "last-server.log").write_text(text)
    for p in (ROOT / "overrides").rglob("*.toml"):
        print(f"{p.name}: {(work / p.relative_to(ROOT / 'overrides')).stat().st_size} bytes after boot")
    print(f"peak RSS: {peak / 1048576:.2f} GiB (heap limit {HEAP})")
    bad = [l for l in text.splitlines() if "/ERROR]" in l or "/FATAL]" in l]
    print(f"{len(bad)} ERROR lines"); print("\n".join(b[:260] for b in bad[:25]))
    if not ok: print(text[-4000:])
    if lost := lost_overrides(work): print("overrides reset by a mod:", lost)
    return ok and not lost


def main():
    mrpack = max((ROOT / "dist").glob("*.mrpack"), key=lambda p: p.stat().st_mtime)
    index = build.read_mrpack(mrpack)
    nf = index["dependencies"]["neoforge"]
    work = Path(tempfile.mkdtemp(prefix="pack-test-", dir=os.environ.get("TMPDIR")))
    try:
        (work / "mods").mkdir(); (work / "client-mods").mkdir()
        def load(f):
            target = work / ("client-mods" if f["env"]["server"] == "unsupported" else "mods") / Path(f["path"]).name
            fetch(f["downloads"][0], target, f["hashes"]["sha512"])
            return target, f["env"]
        with ThreadPoolExecutor(6) as pool:
            files = list(pool.map(load, index["files"]))
        fetch(f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{nf}/neoforge-{nf}-installer.jar", work / "installer.jar")
        scan([p for p, _ in files] + [work / "installer.jar"])
        gaps = {side: dependency_problems([p for p, e in files if e[side.lower()] != "unsupported"], side, index["dependencies"], fml_overrides())
                for side in ("CLIENT", "SERVER")}
        print("dependency problems:", gaps)
        # only mods the client has too: fml.toml is shared, and FML warns about overrides for missing mods
        shared = [p for p, e in files if e["client"] != "unsupported"]
        if unknown := unknown_overrides(shared, fml_overrides()):
            print("overrides/config/fml.toml names mods the client does not have:", unknown)
        if unordered := unordered_addons(shared, fml_overrides()):
            print("no load order towards Create, add +create to dependencyOverrides in overrides/config/fml.toml:", unordered)
        shutil.rmtree(work / "client-mods")
        ok = not any(gaps.values()) and not unordered and not unknown and boot(work, nf)
        print("PASS" if ok else "FAIL", f"| {len(files)} mods, {sum(e['server'] != 'unsupported' for _, e in files)} on the server")
        sys.exit(0 if ok else 1)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
