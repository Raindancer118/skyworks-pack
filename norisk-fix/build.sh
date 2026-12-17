#!/bin/bash
# build.sh <libraries dir of a NeoForge 1.21.1 install>: writes dist/norisk-fix-<version>.jar
set -euo pipefail
cd "$(dirname "$0")"; lib=$1; out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
v=$(sed -n 's/^version = "\(.*\)"/\1/p' META-INF/neoforge.mods.toml)
cp=$(find "$lib" -name 'loader-4.*.jar' -o -name 'log4j-api-*.jar' -o -name 'mergetool-*-api.jar' -o -name 'bus-8.*.jar' | paste -sd:)
javac --release 21 -cp "$cp" -d "$out" $(find src -name '*.java')
cp -r META-INF "$out/"; mkdir -p ../dist; jar --create --file "../dist/norisk-fix-$v.jar" -C "$out" .
echo "dist/norisk-fix-$v.jar"
