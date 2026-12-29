# Rain's Skyworks: downloads every mod from its original source (Modrinth/GitHub/CurseForge), checks the hashes, copies the configs.
# Usage: .\install.ps1 [-Target .\Rains-Skyworks] [-Version 0.7.1]
param([string]$Target = ".\Rains-Skyworks", [string]$Version = "latest")
$ErrorActionPreference = "Stop"; $ProgressPreference = "SilentlyContinue"
$repo = "Raindancer118/skyworks-pack"
$work = Join-Path ([IO.Path]::GetTempPath()) ("skyworks." + [guid]::NewGuid())
New-Item -ItemType Directory $work | Out-Null
try {
  if ($Version -eq "latest") { $Version = (Invoke-RestMethod "https://api.github.com/repos/$repo/releases?per_page=1")[0].tag_name }
  Write-Host "Rain's Skyworks $Version -> $Target"
  $pack = Join-Path $work "pack.zip"
  Invoke-WebRequest "https://github.com/$repo/releases/download/$Version/Rains-Skyworks-$Version.mrpack" -OutFile $pack
  Expand-Archive $pack (Join-Path $work "pack")
  $index = Get-Content (Join-Path $work "pack/modrinth.index.json") -Raw | ConvertFrom-Json
  $files = @($index.files)
  $extra = Join-Path $work "pack/curseforge-only.json"
  if (Test-Path $extra) { $files += (Get-Content $extra -Raw | ConvertFrom-Json).files }
  New-Item -ItemType Directory -Force $Target | Out-Null
  foreach ($f in $files) {
    $dest = Join-Path $Target $f.path
    New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
    if ((Test-Path $dest) -and (Get-FileHash $dest -Algorithm SHA512).Hash -eq $f.hashes.sha512) { Write-Host "ok    $($f.path)"; continue }
    Invoke-WebRequest $f.downloads[0] -OutFile "$dest.part"
    if ((Get-FileHash "$dest.part" -Algorithm SHA512).Hash -ne $f.hashes.sha512) { Remove-Item "$dest.part"; throw "HASH MISMATCH: $($f.path)" }
    Move-Item -Force "$dest.part" $dest; Write-Host "load  $($f.path)"
  }
  $ov = Join-Path $work "pack/overrides"
  if (Test-Path $ov) { Copy-Item "$ov/*" $Target -Recurse -Force }
  Write-Host "Done. NeoForge $($index.dependencies.neoforge) for Minecraft $($index.dependencies.minecraft) is still needed; point your launcher at $Target."
} finally { Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue }
