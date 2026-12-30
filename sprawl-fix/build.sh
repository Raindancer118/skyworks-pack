#!/bin/bash
# build.sh <libraries dir of a NeoForge 1.21.1 client> <sprawlcrafting jar>: tests, then writes dist/sprawl-fix-<version>.jar
set -euo pipefail
cd "$(dirname "$0")"; lib=$1; out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
v=$(sed -n 's/^version = "\(.*\)"/\1/p' META-INF/neoforge.mods.toml)
unzip -q -j "$2" 'META-INF/jarjar/*solver*.jar' -d "$out/solver"
cp="$2:$(find "$out/solver" "$lib" -name '*solver*.jar' -o -name 'client-1.21.1-*-srg.jar' -o -name 'neoforge-21.1.*-universal.jar' -o -name 'loader-4.*.jar' -o -name 'sponge-mixin-*.jar' | paste -sd:)"
mkdir "$out/jar" "$out/test"
javac --release 21 -proc:none -cp "$cp" -d "$out/jar" $(find src -name '*.java')
javac --release 21 -cp "$cp:$out/jar" -d "$out/test" test/*.java
java -Djava.io.tmpdir="$out" -cp "$cp:$out/jar:$out/test" ReachableTest
cp -r META-INF sprawlfix.mixins.json "$out/jar/"; mkdir -p ../dist; jar --create --file "../dist/sprawl-fix-$v.jar" -C "$out/jar" .
echo "dist/sprawl-fix-$v.jar"
