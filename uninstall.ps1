$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcher = Join-Path $here 'launch.vbs'

# Stop only the launcher and player that belong to this installation.
Get-CimInstance Win32_Process -Filter "Name='wscript.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine.Contains($launcher) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
$exe = Join-Path $here 'Melora.exe'
Get-Process -Name Melora |
    Where-Object { $_.Path -and ($_.Path -ieq $exe) } |
    ForEach-Object { Stop-Process -Id $_.Id -Force }
Start-Sleep -Milliseconds 600

# Remove the shortcuts created by the installer.
foreach ($link in @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Melora.lnk'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Melora.lnk')
)) {
    Remove-Item -LiteralPath $link -Force
}

# Remove the per-user Apps & Features entry.
Remove-Item -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Melora' `
    -Recurse -Force

# Leave the directory before deleting the uninstaller itself.
Set-Location $env:TEMP
Remove-Item -LiteralPath $here -Recurse -Force
