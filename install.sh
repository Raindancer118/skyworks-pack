#!/usr/bin/env bash
# Rain's Skyworks: downloads every mod from its original source (Modrinth/GitHub/CurseForge), checks the hashes, copies the configs.
# Usage: ./install.sh [target-dir] [version]     Needs: curl, jq, unzip, sha512sum
set -euo pipefail
target="${1:-./Rains-Skyworks}"; version="${2:-latest}"
repo="Raindancer118/skyworks-pack"
work="$(mktemp -d "${TMPDIR:-/tmp}/skyworks.XXXXXX")"; trap 'rm -rf "$work"' EXIT
if [ "$version" = latest ]; then
  version="$(curl -fsSL "https://api.github.com/repos/$repo/releases?per_page=1" | jq -r '.[0].tag_name')"
fi
echo "Rain's Skyworks $version -> $target"
curl -fsSL -o "$work/pack.mrpack" "https://github.com/$repo/releases/download/$version/Rains-Skyworks-$version.mrpack"
unzip -q "$work/pack.mrpack" -d "$work/pack"
mkdir -p "$target"
extra="$work/pack/curseforge-only.json"; [ -f "$extra" ] || echo '{"files":[]}' > "$extra"
jq -r '.files[] | [.path, .downloads[0], .hashes.sha512] | @tsv' "$work/pack/modrinth.index.json" "$extra" | while IFS=$'\t' read -r path url sha; do
  dest="$target/$path"; mkdir -p "$(dirname "$dest")"
  if [ -f "$dest" ] && [ "$(sha512sum "$dest" | cut -d' ' -f1)" = "$sha" ]; then echo "ok    $path"; continue; fi
  curl -fsSL -o "$dest.part" "$url"
  [ "$(sha512sum "$dest.part" | cut -d' ' -f1)" = "$sha" ] || { echo "HASH MISMATCH: $path" >&2; rm -f "$dest.part"; exit 1; }
  mv "$dest.part" "$dest"; echo "load  $path"
done
[ -d "$work/pack/overrides" ] && cp -r "$work/pack/overrides/." "$target/"
echo "Done. NeoForge $(jq -r '.dependencies.neoforge' "$work/pack/modrinth.index.json") for Minecraft $(jq -r '.dependencies.minecraft' "$work/pack/modrinth.index.json") is still needed; point your launcher at $target."
