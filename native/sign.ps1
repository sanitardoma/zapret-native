<#
.SYNOPSIS
Подпись ZapretNative.exe сертификатом (signtool) или проверка подписи.

.EXAMPLE
.\native\sign.ps1 -Pfx .\cert.pfx -Password secret
.\native\sign.ps1 -Verify
#>
param(
    [string]$Exe = "",
    [string]$Pfx = "",
    [string]$Password = "",
    [string]$Timestamp = "http://timestamp.digicert.com",
    [switch]$Verify
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Exe) { $Exe = Join-Path $root 'bin\ZapretNative.exe' }
if (-not (Test-Path -LiteralPath $Exe)) { throw "Нет файла: $Exe" }

$signtool = Get-Command signtool.exe -ErrorAction SilentlyContinue
if (-not $signtool) {
    $candidates = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin" -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\' } | Sort-Object FullName -Descending | Select-Object -First 1
    if ($candidates) { $signtool = $candidates.FullName }
}
if (-not $signtool) { throw 'signtool.exe не найден: установите Windows SDK' }

if ($Verify) {
    & $signtool verify /pa /v $Exe
    exit $LASTEXITCODE
}
if (-not $Pfx) { throw 'Укажите -Pfx или переменную SIGN_PFX' }
& $signtool sign /f $Pfx /p $Password /fd sha256 /td sha256 /tr $Timestamp $Exe
& $signtool verify /pa $Exe
exit $LASTEXITCODE