<#
.SYNOPSIS
Сборка Python-версии: проверка зависимостей и (по желанию) один exe через PyInstaller.

.EXAMPLE
.\native\build.ps1
.\native\build.ps1 -Exe
#>
param([switch]$Exe)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root
python -m pip install --quiet --upgrade pytest
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Тесты не прошли' }
if ($Exe) {
    python -m pip install --quiet pyinstaller
    python -m PyInstaller --noconfirm --clean --onefile --windowed --name ZapretPython zapret_py\__main__.py
    Write-Host "Готово: $root\dist\ZapretPython.exe"
}