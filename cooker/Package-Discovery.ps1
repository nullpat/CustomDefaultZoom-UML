<#
.SYNOPSIS
Build the small classic .pak that makes a cooked mod visible to the Unblivion Mod Loader.

.DESCRIPTION
The loader finds mods through Unreal's asset registry, and the registry scanner reads classic
paks only -- it cannot see inside an IoStore container. A mod packaged the normal way is
therefore invisible to it, which is the single most common reason a correctly built mod never
appears in the hub.

The fix is a second, tiny pak holding just the cooked .uasset/.umap HEADERS of the packages the
scan must notice. The real packages still load from the mod's own container; this pak only puts
their names in front of the scanner.

Two rules make or break it:

  * The mount point must be the folder being scanned, not the folder the files live in. UE 5.3's
    directory iterator will not enumerate a pak mounted deeper than the scanned path, so a pak
    mounted at Content/Mods/MyMod/ is silently skipped by a scan of /Game/Mods.
  * UnrealPak derives the mount from the common prefix of the entries. A throwaway stamp file
    written at the scan root is what holds the mount up there.

Scan roots the loader uses: /Game/Mods (mod info data assets) and /Game/Maps/VerticalSlice
(interior maps). Every package passed in one call must sit under the same root.

Author-side only: reads cooked output, writes a pak into the output folder. The game is untouched.

.PARAMETER CookedContentRoot
The cook's Content directory, i.e. the folder that directly contains Mods\ or Maps\.
Typically <Project>\Saved\Cooked\Windows\<Project>\Content.

.PARAMETER Packages
One or more /Game package paths without an object suffix, e.g. /Game/Mods/MyMod/DA_MyModModInfo.

.PARAMETER OutputPak
Path of the pak to create. Must not already exist.

.PARAMETER UnrealPak
UnrealPak.exe from a UE 5.3 install (Engine\Binaries\Win64\UnrealPak.exe).

.EXAMPLE
pwsh -File Package-Discovery.ps1 -CookedContentRoot 'D:\Proj\Saved\Cooked\Windows\Proj\Content' `
  -Packages /Game/Mods/MyMod/DA_MyModModInfo -OutputPak 'D:\out\MyModDiscovery_P.pak' `
  -UnrealPak 'C:\UE_5.3\Engine\Binaries\Win64\UnrealPak.exe'
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$CookedContentRoot,
    [Parameter(Mandatory)][string[]]$Packages,
    [Parameter(Mandatory)][string]$OutputPak,
    [Parameter(Mandatory)][string]$UnrealPak
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Scan roots the loader's BP_ModHub passes to ScanPathsSynchronous. A package under any other
# path can be packaged perfectly and still never be looked at. Longest first: /Game/Maps/VerticalSlice
# must win before a prefix test could match a shorter root.
$scanRoots = @('/Game/Maps/VerticalSlice', '/Game/Mods')

$selected = @($Packages | ForEach-Object { $_.TrimEnd('/') } | Sort-Object -Unique)
foreach ($package in $selected) {
    if ($package -notmatch '^/Game/[A-Za-z0-9_]+(/[A-Za-z0-9_]+)+$' -or $package.Contains('//')) {
        throw "Not a /Game package path without an object suffix: $package"
    }
}
$root = $scanRoots | Where-Object { $selected[0] -like "$_/*" } | Select-Object -First 1
if (-not $root) { throw "Packages must live under one of: $($scanRoots -join ', '). Got: $($selected[0])" }
foreach ($package in $selected) {
    if ($package -notlike "$root/*") { throw "All packages must share one scan root ($root): $package" }
}

$CookedContentRoot = [IO.Path]::GetFullPath($CookedContentRoot)
$OutputPak = [IO.Path]::GetFullPath($OutputPak)
$UnrealPak = [IO.Path]::GetFullPath($UnrealPak)
if (-not (Test-Path -LiteralPath $UnrealPak -PathType Leaf)) { throw "UnrealPak.exe not found: $UnrealPak" }
if (Test-Path -LiteralPath $OutputPak) { throw "Output already exists; build into a fresh directory: $OutputPak" }
New-Item -ItemType Directory -Force -Path (Split-Path $OutputPak) | Out-Null

# Content-relative form of the scan root, e.g. Mods or Maps/VerticalSlice.
$rootRelative = $root.Substring('/Game/'.Length)
$mount = "../../../OblivionRemastered/Content/$rootRelative/"

$headers = foreach ($package in $selected) {
    $relative = $package.Substring('/Game/'.Length)
    $stem = Join-Path $CookedContentRoot ($relative -replace '/', '\')
    $candidates = @(@("$stem.uasset", "$stem.umap") | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })
    if (@($candidates).Count -ne 1) {
        throw "Expected exactly one cooked header for $package under $CookedContentRoot. Cook it first."
    }
    $suffix = $relative.Substring($rootRelative.Length + 1) + [IO.Path]::GetExtension($candidates[0])
    [pscustomobject]@{
        Package  = $package
        Source   = $candidates[0]
        Target   = "$mount$suffix"
        Relative = $suffix
        Sha256   = (Get-FileHash -LiteralPath @($candidates)[0] -Algorithm SHA256).Hash
    }
}

$identity = [Convert]::ToHexString(
    [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes(($selected -join '|')))
).Substring(0, 24).ToLowerInvariant()
$work = Join-Path (Split-Path $OutputPak) "discovery-build-$identity"
if (Test-Path -LiteralPath $work) { throw "Build identity already exists; keep the earlier record: $work" }
New-Item -ItemType Directory -Path $work | Out-Null

# The stamp exists only to sit at the scan root so UnrealPak's common-prefix rule puts the mount
# there. Nothing ever reads its contents.
$stamp = Join-Path $work "$identity.discovery"
[IO.File]::WriteAllText($stamp, "Unblivion Mod Loader discovery v1`n$($selected -join "`n")`n", [Text.UTF8Encoding]::new($false))

$lines = @(foreach ($header in $headers) { '"{0}" "{1}"' -f $header.Source, $header.Target })
$lines += '"{0}" "{1}{2}.discovery"' -f $stamp, $mount, $identity
$response = Join-Path $work 'pak-response.txt'
[IO.File]::WriteAllLines($response, $lines, [Text.UTF8Encoding]::new($false))

& $UnrealPak $OutputPak "-Create=$response" -compress *> (Join-Path $work 'pack.log')
if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $OutputPak)) { throw "UnrealPak failed; see $work\pack.log" }
& $UnrealPak $OutputPak -Test *> (Join-Path $work 'verify.log')
if ($LASTEXITCODE) { throw "Discovery pak failed verification; see $work\verify.log" }
& $UnrealPak $OutputPak -List *> (Join-Path $work 'list.log')
if ($LASTEXITCODE) { throw "Discovery pak listing failed; see $work\list.log" }

# Entries are listed relative to the mount, so this also proves the mount came out where it must.
$entries = @(Select-String -LiteralPath (Join-Path $work 'list.log') -Pattern '"([^"]+)" offset:' |
             ForEach-Object { $_.Matches[0].Groups[1].Value })
$expected = @($headers.Relative) + @("$identity.discovery")
if (Compare-Object ($entries | Sort-Object) ($expected | Sort-Object)) {
    throw "Discovery pak entries differ. Got: $($entries -join ', ')"
}
$mounts = [regex]::Matches([Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($OutputPak)), '\.\./\.\./\.\./[ -~]*')
if ($mounts.Count -ne 1 -or $mounts[0].Value -ne $mount) {
    throw "Mount point is '$(($mounts | ForEach-Object { $_.Value }) -join ', ')', expected '$mount'."
}

[ordered]@{
    schema  = 'unblivion-discovery-pak-v1'
    mount   = $mount
    entries = @($headers | ForEach-Object { [ordered]@{ package = $_.Package; sha256 = $_.Sha256 } })
    output  = $OutputPak
    sha256  = (Get-FileHash -LiteralPath $OutputPak -Algorithm SHA256).Hash
    bytes   = (Get-Item -LiteralPath $OutputPak).Length
} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $work 'packaged.json') -Encoding utf8

Write-Output "Discovery pak: $OutputPak"
Write-Output "  mount   $mount"
Write-Output "  entries $($headers.Count) header(s) + stamp"
Write-Output "  record  $work"
