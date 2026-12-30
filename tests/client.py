#!/usr/bin/env python3
"""Lets a client with the mods of the .noriskpack join a throwaway server. No window, no GPU, no sound.
Usage: client.py [other.noriskpack]     Needs uvx, Xvfb and ImageMagick."""
import json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import startup
from startup import JAVA, ROOT, build

PORT, DISPLAY = 25598, ":97"
JOINED = 60  # seconds the player has to stay connected


def unpack_client(pack, target):
    """What the NoRisk launcher does on import: overrides plus every linked mod."""
    with zipfile.ZipFile(pack) as z:
        profile = json.loads(z.read("profile.json"))
        for n in z.namelist():
            if n.startswith("overrides/") and not n.endswith("/"):
                dest = target / n.removeprefix("overrides/")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(n))
    (target / "mods").mkdir(exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda m: startup.fetch(m["source"]["download_url"], target / "mods" / m["source"]["file_name"]), profile["mods"]))
    return profile


def wait_for(pattern, log, process, seconds):
    end = time.time() + seconds
    while time.time() < end and process.poll() is None:
        if log.exists() and re.search(pattern, log.read_text(errors="ignore")):
            return True
        time.sleep(1)
    return False


def main():
    newest = lambda ext: max((ROOT / "dist").glob(f"*.{ext}"), key=lambda p: p.stat().st_mtime)
    work = Path(tempfile.mkdtemp(prefix="pack-client-", dir=os.environ.get("TMPDIR")))
    server, client, running = work / "server", work / "client", []
    try:
        client.mkdir(); (server / "mods").mkdir(parents=True)
        profile = unpack_client(sys.argv[1] if len(sys.argv) > 1 else newest("noriskpack"), client)
        nf = profile["loader_version"]
        for f in build.read_mrpack(newest("mrpack"))["files"]:
            if f["env"]["server"] != "unsupported":
                if (client / f["path"]).exists():
                    shutil.copy(client / f["path"], server / "mods")
                else:  # server-only mods are not in the client pack
                    startup.fetch(f["downloads"][0], server / f["path"], f["hashes"]["sha512"])
        startup.fetch(f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{nf}/neoforge-{nf}-installer.jar", server / "installer.jar")
        subprocess.run([JAVA, f"-Djava.io.tmpdir={work}", "-jar", "installer.jar", "--installServer", str(server)], cwd=server, check=True, capture_output=True, timeout=600)
        shutil.copytree(ROOT / "overrides", server, dirs_exist_ok=True)
        (server / "eula.txt").write_text("eula=true\n")
        (server / "server.properties").write_text(f"online-mode=false\nserver-ip=127.0.0.1\nserver-port={PORT}\nlevel-seed=1\nview-distance=5\nsimulation-distance=4\n")
        voice = server / "config" / "voicechat" / "voicechat-server.properties"  # its default port would clash with a parallel tests/startup.py
        voice.parent.mkdir(parents=True, exist_ok=True)
        voice.write_text("port=25698\n")
        (client / "options.txt").write_text("onboardAccessibility:false\nskipMultiplayerWarning:true\nrenderDistance:4\nmaxFps:10\ntutorialStep:none\nsoundCategory_master:0.0\n")
        horizons = client / "config" / "DistantHorizons.toml"  # its update dialog would block the join
        horizons.write_text("_version = 6\n[client.advanced.autoUpdater]\nenableAutoUpdater = false\n")
        server_log, client_log = ROOT / "dist" / "client-test-server.log", ROOT / "dist" / "client-test.log"
        env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"} | {
            "DISPLAY": DISPLAY, "LIBGL_ALWAYS_SOFTWARE": "1", "__GLX_VENDOR_LIBRARY_NAME": "mesa", "ALSOFT_DRIVERS": "null"}
        with server_log.open("w") as so, client_log.open("w") as co:
            srv = subprocess.Popen([JAVA, "-Xmx4G", f"-Djava.io.tmpdir={work}", f"@libraries/net/neoforged/neoforge/{nf}/unix_args.txt", "nogui"],
                                   cwd=server, stdin=subprocess.PIPE, stdout=so, stderr=subprocess.STDOUT, text=True)
            running.append(srv)
            xvfb = subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", "1280x720x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            running.append(xvfb)
            if not wait_for(r"Done \(", server_log, srv, 300):
                raise SystemExit("server did not start, see " + str(server_log))
            cli = subprocess.Popen(["uvx", "portablemc", "--main-dir", str(work / "game"), "start", "--mc-dir", str(client), "--username", "PackTest",
                                    "--jvm", JAVA, f"--jvm-arg=-Xmx5G,-Djava.io.tmpdir={work}", "--join-server", "127.0.0.1", "--join-server-port", str(PORT),
                                    f"neoforge::{nf}"], cwd=client, env=env, stdout=co, stderr=subprocess.STDOUT, start_new_session=True)
            running.append(cli)
            joined = wait_for("PackTest joined the game", server_log, cli, 700)
            if joined:
                time.sleep(JOINED)
            subprocess.run(["import", "-display", DISPLAY, "-window", "root", str(ROOT / "dist" / "client-test.png")], check=False)
            stayed = joined and cli.poll() is None and "PackTest left the game" not in server_log.read_text(errors="ignore")
        print("PASS" if stayed else "FAIL", f"| {len(list((client / 'mods').glob('*.jar')))} mods, joined: {joined}, still connected after {JOINED}s: {stayed}")
        for report in (client / "crash-reports").glob("*.txt"):
            shutil.copy(report, ROOT / "dist" / "client-test-crash.txt"); print("crash report: dist/client-test-crash.txt")
        sys.exit(0 if stayed else 1)
    finally:
        for p in reversed(running):
            if p.poll() is None:
                os.killpg(p.pid, 15) if p.args[0] == "uvx" else p.terminate()
                try: p.wait(30)
                except subprocess.TimeoutExpired: p.kill()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
