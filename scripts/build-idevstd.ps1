<#
.SYNOPSIS
    Cross-compiles the idevstd binary for the five supported platforms into
    tmp/idev-std/dist/<os>-<arch>/idevstd[.exe], relative to the repo root.

.DESCRIPTION
    PowerShell equivalent of scripts/build-idevstd.sh for a Windows
    host. Same targets, same output layout,
    same env handling. Per SR1210, Go build/module/tmp caches are pinned
    under the repo's own tmp/_cache/main/{go-build,go-mod,go-tmp}/ and never
    touch the system temp directory.

.PARAMETER HostOnly
    Build only for the current host GOOS/GOARCH, to
    tmp/idev-std/dist/host/idevstd(.exe), instead of all five cross
    targets.

.PARAMETER SkipTests
    Skip `go vet` and `go test` (./cmd/... ./internal/...) before building.

.PARAMETER BundleTag
    Embed the runtime release at this tag (e.g. v0.27.0): write
    internal\embedded\{runtime.bundle,bundle.json} and build with
    -tags idevstd_embedded. Without it the binary has no embedded runtime.

.PARAMETER Archive
    Also package every binary built in this run into tmp\idev-std\release\
    (the directory is recreated):
        idevstd-<version>-<os>-<arch>.zip     (Windows, top-level idevstd.exe)
        idevstd-<version>-<os>-<arch>.tar.gz  (Unix, top-level idevstd, mode 0755)
    and write tmp\idev-std\release\checksums.txt with "<sha256>  <filename>"
    lines sorted by filename (LF newlines). Combined with -HostOnly only the
    host platform is packaged.

.EXAMPLE
    scripts\build-idevstd.ps1
    scripts\build-idevstd.ps1 -HostOnly
    scripts\build-idevstd.ps1 -SkipTests
    scripts\build-idevstd.ps1 -HostOnly -BundleTag v0.27.0
    scripts\build-idevstd.ps1 -HostOnly -SkipTests -Archive
#>
[CmdletBinding()]
param(
    [switch]$HostOnly,
    [switch]$SkipTests,
    [switch]$Archive,
    [string]$BundleTag = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path

$Version = (Get-Content -Raw (Join-Path $RepoRoot "cmd\idevstd\VERSION")).Trim()

$Commit = "unknown"
$GitCmd = Get-Command git -ErrorAction SilentlyContinue
if ($GitCmd) {
    Push-Location $RepoRoot
    try {
        $CommitOut = git rev-parse --short HEAD 2>$null
        if ($LASTEXITCODE -eq 0 -and $CommitOut) {
            $Commit = $CommitOut.Trim()
        }
    } finally {
        Pop-Location
    }
}

$env:GOCACHE = Join-Path $RepoRoot "tmp\_cache\main\go-build"
$env:GOMODCACHE = Join-Path $RepoRoot "tmp\_cache\main\go-mod"
$env:GOTMPDIR = Join-Path $RepoRoot "tmp\_cache\main\go-tmp"
New-Item -ItemType Directory -Force -Path $env:GOCACHE | Out-Null
New-Item -ItemType Directory -Force -Path $env:GOMODCACHE | Out-Null
New-Item -ItemType Directory -Force -Path $env:GOTMPDIR | Out-Null

$Ldflags = "-s -w -X main.version=$Version -X main.commit=$Commit"

$Tags = @()
if ($BundleTag) {
    $EmbeddedDir = Join-Path $RepoRoot "internal\embedded"
    $BundlePath = Join-Path $EmbeddedDir "runtime.bundle"
    $Revision = (git -C $RepoRoot rev-parse --verify "$BundleTag^{commit}")
    if ($LASTEXITCODE -ne 0 -or -not $Revision) { throw "tag not found: $BundleTag" }
    $Revision = $Revision.Trim()
    git -C $RepoRoot bundle create $BundlePath $BundleTag
    if ($LASTEXITCODE -ne 0) { throw "git bundle create failed" }
    git -C $RepoRoot bundle verify $BundlePath | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "git bundle verify failed" }
    $Release = $BundleTag -replace '^v', ''
    $BundleSha = (Get-FileHash -Algorithm SHA256 $BundlePath).Hash.ToLowerInvariant()
    $Meta = '{"release":"' + $Release + '","revision":"' + $Revision + '","bundle_sha256":"' + $BundleSha + '"}'
    [System.IO.File]::WriteAllText((Join-Path $EmbeddedDir "bundle.json"), $Meta + "`n", (New-Object System.Text.UTF8Encoding $false))
    $Tags = @("-tags", "idevstd_embedded")
}

Push-Location $RepoRoot
try {
    if (-not $SkipTests) {
        go vet @Tags ./cmd/... ./internal/...
        if ($LASTEXITCODE -ne 0) { throw "go vet failed" }
        go test @Tags ./cmd/... ./internal/...
        if ($LASTEXITCODE -ne 0) { throw "go test failed" }
    }

    $DistRoot = Join-Path $RepoRoot "tmp\idev-std\dist"

    function Build-One {
        param(
            [string]$GoOS,
            [string]$GoArch,
            [string]$OutDir
        )
        $OutName = "idevstd"
        if ($GoOS -eq "windows") {
            $OutName = "idevstd.exe"
        }
        New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
        $env:CGO_ENABLED = "0"
        $env:GOOS = $GoOS
        $env:GOARCH = $GoArch
        $OutPath = Join-Path $OutDir $OutName
        go build @Tags -ldflags $Ldflags -o $OutPath ./cmd/idevstd
        if ($LASTEXITCODE -ne 0) { throw "go build failed for $GoOS/$GoArch" }
        Write-Output $OutPath
    }

    function New-ReleaseArchive {
        param(
            [string]$GoOS,
            [string]$GoArch,
            [string]$OutDir,
            [string]$ReleaseRoot
        )
        $BinName = "idevstd"
        if ($GoOS -eq "windows") {
            $BinName = "idevstd.exe"
        }
        $Src = Join-Path $OutDir $BinName
        if (-not (Test-Path -LiteralPath $Src -PathType Leaf)) {
            throw "missing built binary: $Src"
        }
        $BaseName = "idevstd-$Version-$GoOS-$GoArch"
        if ($GoOS -eq "windows") {
            $ArchiveName = "$BaseName.zip"
            $Dst = Join-Path $ReleaseRoot $ArchiveName
            Compress-Archive -Path $Src -DestinationPath $Dst -Force
        } else {
            $ArchiveName = "$BaseName.tar.gz"
            $Dst = Join-Path $ReleaseRoot $ArchiveName
            $PyCmd = Get-Command python3 -ErrorAction SilentlyContinue
            if (-not $PyCmd) { $PyCmd = Get-Command python -ErrorAction SilentlyContinue }
            if ($PyCmd) {
                $PyCode = @'
import os
import sys
import tarfile

src, dst = sys.argv[1], sys.argv[2]
if os.path.exists(dst):
    os.remove(dst)
info = tarfile.TarInfo(name=os.path.basename(src))
info.size = os.path.getsize(src)
info.mode = 0o755
info.mtime = int(os.path.getmtime(src))
with open(src, "rb") as f, tarfile.open(dst, "w:gz") as tf:
    tf.addfile(info, f)
'@
                $PyCode | & $PyCmd.Source - $Src $Dst
                if ($LASTEXITCODE -ne 0) { throw "python tarfile failed for $GoOS/$GoArch" }
            } else {
                $TarCmd = Get-Command tar -ErrorAction SilentlyContinue
                if (-not $TarCmd) { throw "tar or python is required to archive $GoOS/$GoArch" }
                & $TarCmd.Source -czf $Dst -C $OutDir $BinName
                if ($LASTEXITCODE -ne 0) { throw "tar failed for $GoOS/$GoArch" }
            }
        }
        return $ArchiveName
    }

    $Targets = @()
    if ($HostOnly) {
        $HostGoOS = (go env GOOS).Trim()
        $HostGoArch = (go env GOARCH).Trim()
        $Targets = @(
            @{ GoOS = $HostGoOS; GoArch = $HostGoArch; OutDir = (Join-Path $DistRoot "host") }
        )
    } else {
        $Targets = @(
            @{ GoOS = "linux"; GoArch = "amd64"; OutDir = (Join-Path $DistRoot "linux-amd64") },
            @{ GoOS = "linux"; GoArch = "arm64"; OutDir = (Join-Path $DistRoot "linux-arm64") },
            @{ GoOS = "darwin"; GoArch = "amd64"; OutDir = (Join-Path $DistRoot "darwin-amd64") },
            @{ GoOS = "darwin"; GoArch = "arm64"; OutDir = (Join-Path $DistRoot "darwin-arm64") },
            @{ GoOS = "windows"; GoArch = "amd64"; OutDir = (Join-Path $DistRoot "windows-amd64") }
        )
    }

    foreach ($Target in $Targets) {
        Build-One -GoOS $Target.GoOS -GoArch $Target.GoArch -OutDir $Target.OutDir
    }

    if ($Archive) {
        $ReleaseRoot = Join-Path $RepoRoot "tmp\idev-std\release"
        if (Test-Path -LiteralPath $ReleaseRoot) {
            Remove-Item -LiteralPath $ReleaseRoot -Recurse -Force
        }
        New-Item -ItemType Directory -Force -Path $ReleaseRoot | Out-Null

        $ArchiveNames = @()
        foreach ($Target in $Targets) {
            $ArchiveNames += New-ReleaseArchive -GoOS $Target.GoOS -GoArch $Target.GoArch -OutDir $Target.OutDir -ReleaseRoot $ReleaseRoot
        }

        $Lines = @()
        foreach ($Name in ($ArchiveNames | Sort-Object)) {
            $Hash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $ReleaseRoot $Name)).Hash.ToLowerInvariant()
            $Lines += "$Hash  $Name"
        }
        $ChecksumsPath = Join-Path $ReleaseRoot "checksums.txt"
        $Text = ($Lines -join "`n") + "`n"
        [System.IO.File]::WriteAllText($ChecksumsPath, $Text, (New-Object System.Text.UTF8Encoding $false))
        Write-Output $ChecksumsPath
    }
} finally {
    Pop-Location
    Remove-Item Env:\GOOS -ErrorAction SilentlyContinue
    Remove-Item Env:\GOARCH -ErrorAction SilentlyContinue
    Remove-Item Env:\CGO_ENABLED -ErrorAction SilentlyContinue
}
