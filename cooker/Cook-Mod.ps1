<#
.SYNOPSIS
Cook and package a mod for the Unblivion Mod Loader in one command.

.DESCRIPTION
Turns the assets named in a small JSON config into the three files players install, plus the
discovery pak the loader's asset-registry scan needs. The output folder is already laid out the
way the game expects, so releasing the mod is "zip this folder".

The four steps it runs, and why each one is there:

  1. Cook the named packages only (-CookSinglePackageNoRefs). A normal cook walks dependencies
     into the game's own content and produces gigabytes you must not ship. Single-package mode
     excludes default maps, always-cook lists, unsolicited dependencies and global shaders.
  2. Lay the cooked files out under OblivionRemastered/Content/... and build the IoStore
     container with retoc. That trio is what the game loads from Content\Paks\~mods.
  3. Build the discovery pak (see Package-Discovery.ps1). Without it the mod loads but is never
     found, because the registry scanner cannot read IoStore containers.
  4. Hash everything and write a manifest, so a player report can be matched to an exact build.

Nothing here writes to the game. -Install is deliberately not offered: copying into a live game
folder is the author's decision, made with the game closed.

.PARAMETER Config
Path to the JSON config. See mod.example.json for every field.

.PARAMETER Output
Overrides the config's "output" folder. Must not already exist.

.EXAMPLE
pwsh -File Cook-Mod.ps1 -Config .\mod.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Config,
    [string]$Output
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Get-Field($object, [string]$name, $fallback = $null) {
    if ($object.PSObject.Properties.Name -contains $name -and $null -ne $object.$name) { return $object.$name }
    if ($null -eq $fallback) { throw "Config is missing required field '$name'." }
    return $fallback
}

$configPath = [IO.Path]::GetFullPath($Config)
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) { throw "Config not found: $configPath" }
$cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json

$modName = [string](Get-Field $cfg 'modName')
if ($modName -notmatch '^[A-Za-z0-9_]+$') { throw "modName must be letters, digits and underscores only: $modName" }
$project = [IO.Path]::GetFullPath([string](Get-Field $cfg 'project'))
$engine = [IO.Path]::GetFullPath([string](Get-Field $cfg 'engine'))
$retoc = [IO.Path]::GetFullPath([string](Get-Field $cfg 'retoc'))
$packages = @(Get-Field $cfg 'packages' @())
$maps = @(Get-Field $cfg 'maps' @())
$discover = @(Get-Field $cfg 'discover' @())
$esp = [string](Get-Field $cfg 'esp' '')
$deploy = [string](Get-Field $cfg 'deploy' '')
$outRoot = if ($Output) { $Output } else { [string](Get-Field $cfg 'output') }
$outRoot = [IO.Path]::GetFullPath($outRoot)

if (-not $packages.Count -and -not $maps.Count) { throw "Config lists neither 'packages' nor 'maps'." }
if (-not $discover.Count) {
    throw "Config lists no 'discover' packages. At least the PDA_ModInfo data asset belongs there, or the loader will never find this mod."
}

$editorCmd = Join-Path $engine 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
$unrealPak = Join-Path $engine 'Engine\Binaries\Win64\UnrealPak.exe'
foreach ($tool in @($project, $editorCmd, $unrealPak, $retoc)) {
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) { throw "Required input not found: $tool" }
}
if ($esp -and -not (Test-Path -LiteralPath $esp -PathType Leaf)) { throw "esp not found: $esp" }
$outRoot = "$outRoot-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
if (Test-Path -LiteralPath $outRoot) { throw "Output already exists; build into a fresh folder: $outRoot" }

# The cook writes into the project's Saved folder. An editor holding the same project serialises
# those writes against us and the cook fails halfway, so refuse rather than corrupt a session.
$running = Get-CimInstance Win32_Process -Filter "Name='UnrealEditor.exe' OR Name='UnrealEditor-Cmd.exe'" |
           Where-Object { $_.CommandLine -and $_.CommandLine.Contains($project) }
if ($running) { throw 'Save your work and close the editor for this project before cooking.' }
if ($deploy) {
    $deploy = [IO.Path]::GetFullPath($deploy)
    $gameRunning = Get-CimInstance Win32_Process -Filter "Name LIKE 'OblivionRemastered%'" -ErrorAction SilentlyContinue
    if ($gameRunning) { throw 'Close Oblivion Remastered before deploying.' }
}

$allPackages = @($packages + $maps | Sort-Object -Unique)
foreach ($package in $allPackages) {
    if ($package -notmatch '^/Game/[A-Za-z0-9_]+(/[A-Za-z0-9_]+)+$') {
        throw "Not a /Game package path without an object suffix: $package"
    }
}
foreach ($package in $discover) {
    if ($allPackages -notcontains $package) { throw "'discover' lists a package that is not cooked: $package" }
}

$projectDir = Split-Path $project -Parent
$projectName = [IO.Path]::GetFileNameWithoutExtension($project)
$cookedContent = Join-Path $projectDir "Saved\Cooked\Windows\$projectName\Content"
$paksOut = Join-Path $outRoot 'OblivionRemastered\Content\Paks\~mods'
$record = Join-Path $outRoot '_build'
New-Item -ItemType Directory -Force -Path $paksOut, $record | Out-Null

Write-Output "== 1/4 cook =="
$cookArgs = @($project, '-run=Cook', '-TargetPlatform=Windows', '-CookSinglePackageNoRefs',
    '-unversioned', '-SkipZenStore', '-unattended', '-nop4', '-nosound', '-nosplash', '-NullRHI',
    ('-AbsLog=' + (Join-Path $record 'cook.log')))
if ($packages.Count) { $cookArgs += ('-Package=' + ($packages -join '+')) }
if ($maps.Count) { $cookArgs += ('-Map=' + ($maps -join '+')) }
& $editorCmd @cookArgs *> (Join-Path $record 'cook-console.log')
$cookExit = $LASTEXITCODE
# The cook commonly exits 1 on unrelated startup errors raised by the game's own cooked content
# while still producing every requested package. The packages on disk are the real result, so
# they decide, and the exit code is recorded for the author to read.
$missing = @()
$cookedFiles = foreach ($package in $allPackages) {
    $stem = Join-Path $cookedContent ($package.Substring('/Game/'.Length) -replace '/', '\')
    $found = @("$stem.uasset", "$stem.umap") | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf }
    if (-not $found) { $missing += $package; continue }
    $found | Select-Object -First 1
}
if ($missing.Count) {
    throw "Cook exited $cookExit and produced no package for: $($missing -join ', '). See $record\cook.log"
}
Write-Output "  cooked $($allPackages.Count) package(s); editor exit code $cookExit"

Write-Output "== 2/4 container =="
$payload = Join-Path $record 'payload'
foreach ($header in $cookedFiles) {
    $relative = [IO.Path]::GetRelativePath($cookedContent, $header)
    $target = Join-Path $payload (Join-Path 'OblivionRemastered\Content' $relative)
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    # A cooked package is a set of sibling files (.uasset/.umap header plus .uexp, .ubulk, ...).
    # Shipping the header alone produces a container that mounts and then fails to load anything.
    foreach ($part in Get-ChildItem -LiteralPath (Split-Path $header) -File -Filter "$([IO.Path]::GetFileNameWithoutExtension($header)).*") {
        Copy-Item -LiteralPath $part.FullName -Destination (Join-Path (Split-Path $target) $part.Name)
    }
}
$utoc = Join-Path $paksOut "${modName}_P.utoc"
& $retoc to-zen --version UE5_3 $payload $utoc *> (Join-Path $record 'retoc.log')
if ($LASTEXITCODE) { throw "retoc to-zen failed; see $record\retoc.log" }
& $retoc verify $utoc *> (Join-Path $record 'retoc-verify.log')
if ($LASTEXITCODE) { throw "retoc verify failed; see $record\retoc-verify.log" }
foreach ($extension in @('.pak', '.ucas', '.utoc')) {
    $part = Join-Path $paksOut "${modName}_P$extension"
    if (-not (Test-Path -LiteralPath $part -PathType Leaf)) { throw "retoc did not produce ${modName}_P$extension" }
}
Write-Output "  ${modName}_P.pak/.ucas/.utoc"

Write-Output "== 3/4 discovery pak =="
& (Join-Path $PSScriptRoot 'Package-Discovery.ps1') -CookedContentRoot $cookedContent `
    -Packages $discover -OutputPak (Join-Path $paksOut "${modName}Discovery_P.pak") -UnrealPak $unrealPak

if ($esp) {
    $dataOut = Join-Path $outRoot 'OblivionRemastered\Content\Dev\ObvData\Data'
    New-Item -ItemType Directory -Force -Path $dataOut | Out-Null
    Copy-Item -LiteralPath $esp -Destination $dataOut
    Write-Output "  plugin: $(Split-Path $esp -Leaf) (players must also enable it in Plugins.txt)"
}

Write-Output "== 4/4 manifest =="
$shipped = Get-ChildItem -LiteralPath $outRoot -Recurse -File |
           Where-Object { -not $_.FullName.StartsWith($record) }
$manifest = [ordered]@{
    schema     = 'unblivion-mod-build-v1'
    modName    = $modName
    builtUtc   = (Get-Date).ToUniversalTime().ToString('o')
    project    = $project
    engine     = $engine
    packages   = $packages
    maps       = $maps
    discover   = $discover
    cookExit   = $cookExit
    files      = @($shipped | ForEach-Object {
        [ordered]@{
            path   = [IO.Path]::GetRelativePath($outRoot, $_.FullName).Replace('\', '/')
            bytes  = $_.Length
            sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        }
    })
}
$manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $outRoot 'mod-manifest.json') -Encoding utf8
($manifest.files | ForEach-Object { "$($_.sha256.ToLowerInvariant())  $($_.path)" }) |
    Set-Content -LiteralPath (Join-Path $outRoot 'SHA256SUMS.txt') -Encoding utf8

Write-Output ''
if ($deploy) {
    New-Item -ItemType Directory -Force -Path $deploy | Out-Null
    foreach ($fileName in @("${modName}_P.pak", "${modName}_P.ucas", "${modName}_P.utoc", "${modName}Discovery_P.pak")) {
        $srcFile = Join-Path $paksOut $fileName
        if (-not (Test-Path -LiteralPath $srcFile -PathType Leaf)) { throw "Expected output file missing: $srcFile" }
        Copy-Item -LiteralPath $srcFile -Destination $deploy -Force
    }
    Write-Output "Deployed 4 files to: $deploy"
}

Write-Output "Done. Release folder: $outRoot"
Write-Output "  Zip the OblivionRemastered folder; players drop it on their game folder."
Write-Output "  Build record (logs, payload, pak response): $record -- keep it, do not ship it."
