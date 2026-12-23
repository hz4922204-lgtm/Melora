param(
    [string]$InnoSetupCompiler = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $repo "dist\Melora"
$release = Join-Path $repo "release"
$env:PYTHONIOENCODING = "utf-8"

Write-Host "Building Melora with PyInstaller..."
& py -3.12 -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $repo "dist") `
    --workpath (Join-Path $repo "build") `
    (Join-Path $repo "Melora.spec")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

if (-not (Test-Path -LiteralPath (Join-Path $dist "Melora.exe"))) {
    throw "Melora.exe was not produced"
}

$rootFiles = @(
    "README.md",
    "README.zh-CN.md",
    "CHANGELOG.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "launch.vbs"
)
foreach ($name in $rootFiles) {
    Copy-Item -LiteralPath (Join-Path $repo $name) -Destination (Join-Path $dist $name) -Force
}

Copy-Item -LiteralPath (Join-Path $repo "assets") -Destination $dist -Recurse -Force
Copy-Item -LiteralPath (Join-Path $repo "docs") -Destination $dist -Recurse -Force

# Never ship local user data or files that belong to the old installer.
$discard = @(
    "lrc_cache",
    "viz_config.json",
    "lyric_offsets.json",
    "网易云API.txt",
    "spotify_token.txt",
    ".env",
    "Melora.lnk",
    "uninstall.ps1",
    "visualizer.py",
    "make_shortcut.vbs"
)
foreach ($name in $discard) {
    $path = Join-Path $dist $name
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Recurse -Force
    }
}

if (-not $InnoSetupCompiler) {
    $candidates = @(
        "D:\Tools\InnoSetup\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    $InnoSetupCompiler = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $InnoSetupCompiler -or -not (Test-Path -LiteralPath $InnoSetupCompiler)) {
    throw "ISCC.exe was not found. Install Inno Setup 6.7.4+ or pass -InnoSetupCompiler."
}

New-Item -ItemType Directory -Path $release -Force | Out-Null
Write-Host "Compiling the Inno Setup installer..."
& $InnoSetupCompiler (Join-Path $PSScriptRoot "Melora.iss")
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed with exit code $LASTEXITCODE"
}

$installer = Join-Path $release "Melora-Setup.exe"
if (-not (Test-Path -LiteralPath $installer)) {
    throw "Melora-Setup.exe was not produced"
}

$item = Get-Item -LiteralPath $installer
$hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash
Write-Host ("Installer: {0}" -f $item.FullName)
Write-Host ("Size: {0} bytes" -f $item.Length)
Write-Host ("SHA256: {0}" -f $hash)
