<#
.SYNOPSIS
    Cross-compiles the idevstd binary for the three supported platforms into
    tmp/idev-std/dist/<os>-<arch>/idevstd[.exe], relative to the repo root.

.DESCRIPTION
    PowerShell equivalent of scripts/build-idevstd.sh for a Windows
    host. Same targets, same output layout,
    same env handling. Per SR1210, Go build/module/tmp caches are pinned
    under the repo's own tmp/_cache/main/{go-build,go-mod,go-tmp}/ and never
    touch the system temp directory.

.PARAMETER HostOnly
    Build only for the current host GOOS/GOARCH, to
    tmp/idev-std/dist/host/idevstd(.exe), instead of all three cross
    targets.

.PARAMETER SkipTests
    Skip `go vet` and `go test` (./cmd/... ./internal/...) before building.

.PARAMETER BundleTag
    Embed the runtime release at this tag (e.g. v0.27.0): write
    internal\embedded\{runtime.bundle,bundle.json} and build with
    -tags idevstd_embedded. Without it the binary has no embedded runtime.

.EXAMPLE
    scripts\build-idevstd.ps1
    scripts\build-idevstd.ps1 -HostOnly
    scripts\build-idevstd.ps1 -SkipTests
    scripts\build-idevstd.ps1 -HostOnly -BundleTag v0.27.0
#>
[CmdletBinding()]
param(
    [switch]$HostOnly,
    [switch]$SkipTests,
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

    if ($HostOnly) {
        $HostGoOS = (go env GOOS).Trim()
        $HostGoArch = (go env GOARCH).Trim()
        Build-One -GoOS $HostGoOS -GoArch $HostGoArch -OutDir (Join-Path $DistRoot "host")
    } else {
        Build-One -GoOS "linux" -GoArch "amd64" -OutDir (Join-Path $DistRoot "linux-amd64")
        Build-One -GoOS "windows" -GoArch "amd64" -OutDir (Join-Path $DistRoot "windows-amd64")
        Build-One -GoOS "darwin" -GoArch "arm64" -OutDir (Join-Path $DistRoot "darwin-arm64")
    }
} finally {
    Pop-Location
    Remove-Item Env:\GOOS -ErrorAction SilentlyContinue
    Remove-Item Env:\GOARCH -ErrorAction SilentlyContinue
    Remove-Item Env:\CGO_ENABLED -ErrorAction SilentlyContinue
}
