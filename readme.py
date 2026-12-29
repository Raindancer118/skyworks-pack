#!/usr/bin/env python3
"""Builds README.md and cards/*.svg from cards.json. Needs ImageMagick."""
import base64
import json
import subprocess
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
CARDS = ROOT / "cards"

# GitHub strips CSS from READMEs, so each card is an SVG. Without a viewBox it keeps its
# font size and wraps the text on phones instead of shrinking as a whole. The 10px below the card are the gap to the next.
SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="122">
<style>
.card {{ box-sizing: border-box; height: 112px; padding: 0 20px; display: flex; align-items: center; gap: 20px; border-radius: 8px; background: #f0f2f5; color: #1f2328; font: 17px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; }}
img {{ width: 80px; height: 80px; flex: none; border-radius: 7px; }}
b {{ display: block; font-size: 21px; line-height: 1.35; }}
@media (max-width: 600px) {{
  .card {{ padding: 0 14px; gap: 14px; font-size: 14px; line-height: 1.35; }}
  img {{ width: 64px; height: 64px; }}
  b {{ font-size: 17px; line-height: 1.25; }}
}}
@media (prefers-color-scheme: dark) {{ .card {{ background: #1c2129; color: #f0f6fc; }} }}
</style>
<foreignObject width="100%" height="112"><div xmlns="http://www.w3.org/1999/xhtml" class="card"><img src="data:image/webp;base64,{icon}" alt=""/><div><b>{name}</b>{text}</div></div></foreignObject>
</svg>
"""

INTRO = """# Rain's Skyworks

Fabriken bauen und mit Luftschiffen drüberfliegen. Ein Create-Modpack für Minecraft 1.21.1 (NeoForge).

[Neueste Version herunterladen](https://github.com/Raindancer118/skyworks-pack/releases) und importieren: die `.noriskpack`-Datei im NoRisk Client (enthält alles), die `.mrpack`-Datei in Prism oder der Modrinth App. Bei der `.mrpack` fehlt [Let it Walk!](https://www.curseforge.com/minecraft/mc-mods/let-it-walk), das gibt es nur auf CurseForge. Ohne den Mod kommt ihr nicht auf den Server, also legt `let_it_walk-1.0.0.jar` in den Mods-Ordner.

## Mods

"""
OUTRO = "\nWie das Pack gebaut und getestet wird, steht in [BUILD.md](BUILD.md).\n"


def icon(url):
    request = urllib.request.Request(url, headers={"User-Agent": "modpack-builder/1.0"})
    raw = urllib.request.urlopen(request, timeout=20).read()
    # [0]: animated icons become a still image
    cmd = ["magick", "-[0]", "-resize", "160x160", "-strip", "-quality", "88", "webp:-"]
    return base64.b64encode(subprocess.run(cmd, input=raw, capture_output=True, check=True).stdout).decode()


def main():
    mods = json.loads((ROOT / "cards.json").read_text())
    pack = json.loads((ROOT / "pack.json").read_text())
    expected = set(json.loads((ROOT / "pack.lock.json").read_text())) | {g.get("id", g["repo"].split("/")[1]) for g in pack["github"]} | {m["id"] for m in pack.get("curseforge-only", [])}
    if diff := expected ^ {m["id"] for m in mods}:
        raise SystemExit(f"cards.json does not match the pack: {sorted(diff)}")

    CARDS.mkdir(exist_ok=True)
    for old in CARDS.glob("*.svg"):
        old.unlink()
    links = []
    for m in mods:
        svg = SVG.format(icon=icon(m["icon"]), name=escape(m["name"]), text=escape(m["text"]))
        (CARDS / f"{m['id']}.svg").write_text(svg)
        alt = escape(f"{m['name']}: {m['text']}", quote=True)
        links.append(f'<a href="{m["url"]}"><img src="cards/{m["id"]}.svg" width="100%" alt="{alt}"></a>\n')
    (ROOT / "README.md").write_text(INTRO + "".join(links) + OUTRO)
    print(f"{len(mods)} cards")


if __name__ == "__main__":
    main()
