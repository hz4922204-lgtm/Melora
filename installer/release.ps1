param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$NotesFile = "",
    [switch]$SkipTests,
    [switch]$BuildOnly,
    [string]$Python = "python",
    [string]$GhCli = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$release = Join-Path $repo "release"
$tag = "v$Version"
$repoSlug = "hz4922204-lgtm/Melora"

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Step([string]$Message) {
    Write-Host ""
    Write-Host "== $Message" -ForegroundColor Cyan
}

function Assert-Exit([string]$Label) {
    if ($LASTEXITCODE -ne 0) {
        Fail "$Label failed with exit code $LASTEXITCODE"
    }
}

function Invoke-Python {
    & $Python @args
    Assert-Exit "python $($args -join ' ')"
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
}

function Resolve-Gh {
    if ($GhCli) {
        if (-not (Test-Path -LiteralPath $GhCli)) { Fail "gh not found: $GhCli" }
        return (Resolve-Path -LiteralPath $GhCli).Path
    }
    $cmd = Get-Command gh -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = "D:\Tools\gh_cli\bin\gh.exe"
    if (Test-Path -LiteralPath $fallback) { return $fallback }
    Fail "gh CLI not found. Install GitHub CLI or pass -GhCli."
}

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    Fail "Version must look like 1.2.3 (got '$Version')."
}
Set-Location $repo

Step "Preflight"
$inRepo = git rev-parse --is-inside-work-tree 2>$null
if ($LASTEXITCODE -ne 0 -or $inRepo.Trim() -ne "true") {
    Fail "Not a git checkout: $repo"
}

if (-not $BuildOnly) {
    $branch = (git branch --show-current).Trim()
    if ($branch -ne "main") { Fail "Releases must be built from main (current: $branch)." }
    $dirty = git status --porcelain
    if ($dirty) { Fail "Working tree is not clean. Commit or stash the changes first." }
    git rev-parse -q --verify "refs/tags/$tag" 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { Fail "Tag $tag already exists." }

    $gh = Resolve-Gh
    & $gh auth status 2>$null | Out-Null
    Assert-Exit "gh auth status (run 'gh auth login' first)"
}

if (-not $BuildOnly) {
    Step "Check that main contains origin/main"
    git fetch origin main
    Assert-Exit "git fetch origin main"
    # Local release prep commits may be ahead of origin/main; they will be
    # pushed together with the release commit.  Only a diverged or behind
    # branch is rejected.
    git merge-base --is-ancestor origin/main HEAD 2>$null
    if ($LASTEXITCODE -ne 0) {
        $head = (git rev-parse HEAD).Trim()
        $remote = (git rev-parse origin/main).Trim()
        Fail "origin/main ($remote) is not an ancestor of local main ($head). Pull/rebase first."
    }
}

# ------------------------------------------------------------------ notes ----
if (-not $BuildOnly) {
    if (-not $NotesFile) {
        $changelog = Join-Path $repo "CHANGELOG.md"
        $text = [System.IO.File]::ReadAllText($changelog, [System.Text.Encoding]::UTF8)
        $pattern = '(?ms)^##\s+v' + [regex]::Escape($Version) + '\b[^\r\n]*\r?\n(.*?)(?=^##\s+|\z)'
        $match = [regex]::Match($text, $pattern)
        if (-not $match.Success -or -not $match.Groups[1].Value.Trim()) {
            Fail "No '## v$Version' section in CHANGELOG.md and no -NotesFile given."
        }
        $tempNotes = Join-Path ([System.IO.Path]::GetTempPath()) "melora_notes_$Version.md"
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($tempNotes, $match.Groups[1].Value.Trim() + "`n", $utf8)
        $NotesFile = $tempNotes
    }
    if (-not (Test-Path -LiteralPath $NotesFile)) { Fail "Notes file not found: $NotesFile" }
    $NotesFile = (Resolve-Path -LiteralPath $NotesFile).Path
    Write-Host "Release notes: $NotesFile"
}

# ---------------------------------------------------------------- versions ---
Step "Set version $Version in melora_version.py and installer/Melora.iss"
$utf8 = New-Object System.Text.UTF8Encoding($false)
$versionPath = Join-Path $repo "melora_version.py"
$versionText = [System.IO.File]::ReadAllText($versionPath, [System.Text.Encoding]::UTF8)
$versionNew = [regex]::Replace($versionText, '(APP_VERSION = ")[^"]*(")', ('${1}' + $Version + '${2}'))
if ($versionNew -eq $versionText -and $versionText -notmatch ('APP_VERSION = "' + [regex]::Escape($Version) + '"')) {
    Fail "Could not update APP_VERSION in melora_version.py"
}
[System.IO.File]::WriteAllText($versionPath, $versionNew, $utf8)

$issPath = Join-Path $repo "installer\Melora.iss"
$issText = [System.IO.File]::ReadAllText($issPath, [System.Text.Encoding]::UTF8)
$issNew = [regex]::Replace($issText, '(#define AppVersion ")[^"]*(")', ('${1}' + $Version + '${2}'))
$issNew = [regex]::Replace($issNew, '(VersionInfoVersion=)[0-9.]+', ('${1}' + $Version + '.0'))
if ($issNew -notmatch ('#define AppVersion "' + [regex]::Escape($Version) + '"') -or
    $issNew -notmatch ('VersionInfoVersion=' + [regex]::Escape($Version) + '\.0')) {
    Fail "Could not update installer/Melora.iss"
}
[System.IO.File]::WriteAllText($issPath, $issNew, $utf8)
Write-Host "Version sources updated."

# ------------------------------------------------------------------- tests ---
if (-not $SkipTests) {
    Step "Run offline tests and self-checks"
    $env:QT_QPA_PLATFORM = "offscreen"
    $env:PYTHONIOENCODING = "utf-8"
    Invoke-Python -m unittest discover -s tests
    Invoke-Python layer_selfcheck.py
    Invoke-Python native\verify_native.py
}

# ------------------------------------------------------------------- build ---
Step "Build the installer (PyInstaller + Inno Setup)"
$buildScript = Join-Path $PSScriptRoot "build_installer.ps1"
if (Get-Command powershell -ErrorAction SilentlyContinue) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $buildScript
} else {
    & $buildScript
}
Assert-Exit "installer build"

$installer = Join-Path $release "Melora-Setup.exe"
if (-not (Test-Path -LiteralPath $installer)) { Fail "Installer was not produced: $installer" }

Step "Create Melora-v$Version-Windows-Standalone.zip"
$standalone = Join-Path $release "Melora-v$Version-Windows-Standalone.zip"
$zipTool = Join-Path $PSScriptRoot "make_zip.py"
Invoke-Python $zipTool (Join-Path $repo "dist\Melora") $standalone --prefix Melora

if ($BuildOnly) {
    Step "Build-only summary"
    Write-Host ("Installer : {0} ({1} bytes)" -f $installer, (Get-Item -LiteralPath $installer).Length)
    Write-Host ("SHA256    : {0}" -f (Get-Sha256 $installer))
    Write-Host ("Standalone: {0} ({1} bytes)" -f $standalone, (Get-Item -LiteralPath $standalone).Length)
    Write-Host ("SHA256    : {0}" -f (Get-Sha256 $standalone))
    Write-Host "Version files were updated but nothing was committed, tagged, pushed or uploaded."
    exit 0
}

# --------------------------------------------------------- commit and tag ----
Step "Commit version $Version and create tag $tag"
git add -A
Assert-Exit "git add"
git commit -m "Release $tag"
Assert-Exit "git commit"
git tag -a $tag -m "Melora $tag"
Assert-Exit "git tag"

Step "Create the source zip from tag $tag"
$sourceZip = Join-Path $release "Melora-v$Version-Windows.zip"
if (Test-Path -LiteralPath $sourceZip) { Remove-Item -LiteralPath $sourceZip -Force }
git archive --format=zip --prefix=Melora/ -o $sourceZip $tag
Assert-Exit "git archive"
if (-not (Test-Path -LiteralPath $sourceZip)) { Fail "Source zip was not produced." }

$assets = @($installer, $standalone, $sourceZip)
foreach ($demo in @("Melora-demo-1080p.mp4", "Melora-demo-vertical-1080x1920.mp4")) {
    $demoPath = Join-Path $release $demo
    if (Test-Path -LiteralPath $demoPath) { $assets += $demoPath }
}

Step "Push main and $tag"
git push origin main
Assert-Exit "git push origin main"
git push origin $tag
Assert-Exit "git push origin $tag"

Step "Create GitHub release $tag"
if (-not $gh) { $gh = Resolve-Gh }
$hashBlocks = @()
foreach ($asset in $assets) {
    $item = Get-Item -LiteralPath $asset
    # Keep the -f format string ASCII-only. Windows PowerShell 5.1 reads a
    # BOM-less UTF-8 .ps1 as ANSI, and non-ASCII characters in this format
    # string previously swallowed the {1} placeholder ("Input string was not
    # in a correct format").  The script itself is stored as UTF-8 with BOM.
    $hashBlocks += ("**{0}** ({1} bytes)`nSHA-256: ``{2}``" -f $item.Name, $item.Length, (Get-Sha256 $asset))
}
$appendix = "`n`n## 下载与校验`n`n" + ($hashBlocks -join "`n`n") + "`n"
$releaseNotes = Join-Path ([System.IO.Path]::GetTempPath()) "melora_release_notes_$Version.md"
$notesBody = [System.IO.File]::ReadAllText($NotesFile, [System.Text.Encoding]::UTF8) + $appendix
[System.IO.File]::WriteAllText($releaseNotes, $notesBody, $utf8)
& $gh release create $tag --repo $repoSlug --title "Melora $tag" --notes-file $releaseNotes --verify-tag --latest @assets
Assert-Exit "gh release create"

Step "Release published"
Write-Host "https://github.com/$repoSlug/releases/tag/$tag"
foreach ($asset in $assets) {
    $item = Get-Item -LiteralPath $asset
    Write-Host ("{0}`n  {1} bytes`n  SHA256 {2}" -f $item.Name, $item.Length, (Get-Sha256 $asset))
}
