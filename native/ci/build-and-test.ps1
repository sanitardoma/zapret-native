param(
    [switch]$SkipBuild,
    [switch]$IncludeNetwork
)
# Сборка и все самопроверки. Код возврата 0 — всё прошло.
$ErrorActionPreference = 'Stop'
$native = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $native 'bin\ZapretNative.exe'
$failed = New-Object System.Collections.Generic.List[string]
$passed = 0

function Invoke-Test([string]$name, [string[]]$arguments, [int]$timeoutSec = 180) {
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru -WindowStyle Hidden
    if (-not $process.WaitForExit($timeoutSec * 1000)) {
        try { $process.Kill() } catch { }
        $script:failed.Add($name + ' (таймаут)')
        Write-Host ('[FAIL] ' + $name + ' — таймаут') -ForegroundColor Red
        return
    }
    if ($process.ExitCode -ne 0) {
        $script:failed.Add($name + ' (код ' + $process.ExitCode + ')')
        Write-Host ('[FAIL] ' + $name + ' — код ' + $process.ExitCode) -ForegroundColor Red
        return
    }
    $script:passed++
    Write-Host ('[OK]   ' + $name) -ForegroundColor Green
}

if (-not $SkipBuild) {
    Write-Host 'Сборка...' -ForegroundColor Cyan
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $native 'Build-Native.ps1')
    if ($LASTEXITCODE -ne 0) { Write-Host 'Сборка не удалась' -ForegroundColor Red; exit 1 }
}
if (-not (Test-Path -LiteralPath $exe)) { Write-Host 'Нет exe после сборки' -ForegroundColor Red; exit 1 }

Invoke-Test 'unit' @('--no-elevate', '--selftest:unit') 60
Invoke-Test 'stress' @('--no-elevate', '--selftest:stress') 180
Invoke-Test 'cmd' @('--no-elevate', '--selftest:cmd') 120
Invoke-Test 'blackbox' @('--no-elevate', '--selftest:blackbox') 60
Invoke-Test 'history' @('--no-elevate', '--selftest:history') 60
Invoke-Test 'report' @('--no-elevate', '--selftest:report') 60
Invoke-Test 'updateguard' @('--no-elevate', '--selftest:updateguard') 60
Invoke-Test 'lan' @('--no-elevate', '--selftest:lan') 60
# Telegram-мост проверяем, только если tg-ws-proxy уже скачан
$tgConfig = Join-Path $native 'bin\config.json'
if (Test-Path -LiteralPath $tgConfig) {
    $tgExe = $null
    try { $tgExe = (Get-Content -LiteralPath $tgConfig -Raw -Encoding UTF8 | ConvertFrom-Json).TgExe } catch { }
    if ($tgExe -and (Test-Path -LiteralPath $tgExe)) { Invoke-Test 'tg' @('--no-elevate', '--selftest:tg') 120 }
    else { Write-Host '[SKIP] tg — мост не настроен' -ForegroundColor Yellow }
} else { Write-Host '[SKIP] tg — нет конфига' -ForegroundColor Yellow }
if ($IncludeNetwork) {
    Invoke-Test 'checks' @('--no-elevate', '--selftest:checks') 120
    Invoke-Test 'speed' @('--no-elevate', '--selftest:speed') 120
}
if (([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Invoke-Test 'quic' @('--selftest:quic') 120
} else {
    Write-Host '[SKIP] quic — нужны права администратора' -ForegroundColor Yellow
}

Write-Host ''
if ($failed.Count -eq 0) {
    Write-Host ('Все проверки пройдены: ' + $passed) -ForegroundColor Green
    exit 0
}
Write-Host ('Провалено: ' + ($failed -join ', ')) -ForegroundColor Red
exit 1
