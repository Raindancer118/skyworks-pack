#!/usr/bin/env python3
"""Verifies the built pack: hashes, virus scan, declared mod dependencies (client + server), then boots a throwaway server."""
import hashlib, io, json, os, shutil, subprocess, sys, tempfile, time, tomllib, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JAVA = "/usr/lib/jvm/java-21-openjdk/bin/java"
HEAP = os.environ.get("HEAP", "4G")
PLATFORM = {"minecraft", "neoforge", "java", "forge"}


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
    r = subprocess.run(["clamscan", "-i", "--max-filesize=500M", "--max-scansize=1000M", *map(str, new.values())], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        raise SystemExit("virus scan failed: " + r.stderr)
    cache.write_text(json.dumps(sorted(clean | set(new))))


def read_mods(source):
    """Returns (mod ids, required deps as (owner, dep, side)), including jar-in-jar mods."""
    ids, deps = set(), []
    with zipfile.ZipFile(source) as z:
        names = z.namelist()
        if "META-INF/neoforge.mods.toml" in names:
            t = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            for m in t.get("mods", []):
                ids.add(m["modId"])
                ids.update(m.get("provides", []))
            for owner, entries in t.get("dependencies", {}).items():
                deps += [(owner, d["modId"], d.get("side", "BOTH").upper()) for d in entries
                         if d.get("type", "required").lower() == "required" and d.get("mandatory", True)]
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                i, d = read_mods(io.BytesIO(z.read(n)))
                ids |= i
                deps += d
    return ids, deps


def missing_deps(jars, side):
    ids, deps = set(), []
    for j in jars:
        i, d = read_mods(j)
        ids |= i
        deps += d
    return sorted({f"{o} needs {d}" for o, d, s in deps if s in ("BOTH", side) and d not in ids | PLATFORM})


def boot(work, nf):
    subprocess.run([JAVA, f"-Djava.io.tmpdir={work}", "-jar", "installer.jar", "--installServer", str(work)], cwd=work, check=True, capture_output=True, timeout=600)
    (work / "eula.txt").write_text("eula=true\n")
    (work / "server.properties").write_text("online-mode=false\nserver-ip=127.0.0.1\nlevel-seed=1\nview-distance=8\nsimulation-distance=6\nserver-port=25599\n")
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
    print(f"peak RSS: {peak / 1048576:.2f} GiB (heap limit {HEAP})")
    bad = [l for l in text.splitlines() if "/ERROR]" in l or "/FATAL]" in l]
    print(f"{len(bad)} ERROR lines"); print("\n".join(b[:260] for b in bad[:25]))
    if not ok: print(text[-4000:])
    return ok


def main():
    mrpack = max((ROOT / "dist").glob("*.mrpack"), key=lambda p: p.stat().st_mtime)
    index = json.loads(zipfile.ZipFile(mrpack).read("modrinth.index.json"))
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
        gaps = {"CLIENT": missing_deps([p for p, e in files if e["client"] != "unsupported"], "CLIENT"),
                "SERVER": missing_deps([p for p, e in files if e["server"] != "unsupported"], "SERVER")}
        print("missing dependencies:", gaps)
        shutil.rmtree(work / "client-mods")
        ok = not any(gaps.values()) and boot(work, nf)
        print("PASS" if ok else "FAIL", f"| {len(files)} mods, {sum(e['server'] != 'unsupported' for _, e in files)} on the server")
        sys.exit(0 if ok else 1)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
