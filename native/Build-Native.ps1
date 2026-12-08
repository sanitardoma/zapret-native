#requires -Version 5.1
# Сборка нативного приложения «Запрет» системным компилятором .NET Framework.
# SDK и Visual Studio не нужны: WPF входит в Windows 10/11.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\Build-Native.ps1
#
param(
    [string]$OutDir = '',
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$srcDir = Join-Path $root 'src'
if (-not $OutDir) { $OutDir = Join-Path $root 'bin' }
if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }

$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$csc = Join-Path $framework 'csc.exe'
if (-not (Test-Path -LiteralPath $csc)) {
    $csc = Join-Path (Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319') 'csc.exe'
}
if (-not (Test-Path -LiteralPath $csc)) { throw 'Не найден csc.exe из .NET Framework 4.x' }

$gac = Join-Path $env:WINDIR 'Microsoft.NET\assembly'
function Gac-Dll([string]$name) {
    # Копия в каталоге Framework уже входит в набор ссылок компилятора по умолчанию:
    # если указать её же из GAC, csc ругается CS1703 «сборка уже подключена».
    $local = Join-Path $framework ($name + '.dll')
    if (Test-Path -LiteralPath $local) { return $local }
    foreach ($area in @('GAC_MSIL', 'GAC_32', 'GAC_64')) {
        $dir = Join-Path (Join-Path $gac $area) $name
        if (Test-Path -LiteralPath $dir) {
            $found = Get-ChildItem -LiteralPath $dir -Recurse -Filter "$name.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($found) { return $found.FullName }
        }
    }
    return $null
}

$references = @(
    (Join-Path $framework 'WPF\PresentationFramework.dll'),
    (Join-Path $framework 'WPF\PresentationCore.dll'),
    (Join-Path $framework 'WPF\WindowsBase.dll'),
    (Gac-Dll 'System.Xaml'),
    (Gac-Dll 'System.Web.Extensions'),
    (Gac-Dll 'System.Security'),
    (Gac-Dll 'System.Net.Http'),
    (Gac-Dll 'System.Drawing'),
    (Gac-Dll 'System.Windows.Forms')
)
foreach ($reference in $references) {
    if (-not $reference -or -not (Test-Path -LiteralPath $reference)) { throw "Не найдена сборка: $reference" }
}

$sources = @(Get-ChildItem -LiteralPath $srcDir -Filter '*.cs' | Sort-Object Name | ForEach-Object { $_.FullName })
if ($sources.Count -eq 0) { throw "В $srcDir нет файлов .cs" }

$outExe = Join-Path $OutDir 'ZapretNative.exe'
$arguments = @('/nologo', '/target:winexe', '/platform:anycpu', '/optimize+', '/codepage:65001', '/warn:4', ('/out:' + $outExe))
$icon = Join-Path $root 'assets\app.ico'
if (Test-Path -LiteralPath $icon) {
    $arguments += ('/win32icon:' + $icon)
    $arguments += ('/resource:' + $icon + ',app.ico')
}
foreach ($reference in $references) { $arguments += ('/r:' + $reference) }
$arguments += $sources

Write-Host ("Файлов: {0}; вывод: {1}" -f $sources.Count, $outExe) -ForegroundColor Cyan
if ($CheckOnly) {
    Write-Host ('csc: ' + $csc)
    foreach ($reference in $references) { Write-Host ('  ref: ' + $reference) }
    exit 0
}

if (Test-Path -LiteralPath $outExe) { Remove-Item -LiteralPath $outExe -Force }
$log = & $csc $arguments 2>&1
$code = $LASTEXITCODE
$log | ForEach-Object { $_ }
if ($code -ne 0) {
    Write-Host ("Сборка не удалась, код $code") -ForegroundColor Red
    exit $code
}
if (-not (Test-Path -LiteralPath $outExe)) { throw 'csc завершился без ошибок, но exe не создан' }
$info = Get-Item -LiteralPath $outExe
Write-Host ("Готово: {0} ({1:N0} КБ)" -f $outExe, ($info.Length / 1KB)) -ForegroundColor Green
exit 0
