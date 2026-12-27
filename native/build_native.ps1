param(
    [string]$Compiler = "gcc"
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path $here "gl_fast.c"
$out = Join-Path $here "gl_fast.dll"

& $Compiler -O3 -fopenmp -ffast-math -shared -static-libgcc `
    -o $out $src -lm
if ($LASTEXITCODE -ne 0) {
    throw "gl_fast.dll build failed (exit $LASTEXITCODE)"
}

Get-FileHash -Algorithm SHA256 -LiteralPath $out |
    Select-Object Hash, Path
