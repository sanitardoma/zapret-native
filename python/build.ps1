<#
.SYNOPSIS
Сборка Python-версии: проверка зависимостей и (по желанию) один exe через PyInstaller.

.EXAMPLE
.\build.ps1
.\build.ps1 -Exe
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
    # webui: HTML, CSS и JS лежат отдельными файлами и должны попасть внутрь exe.
    # pywebview выбирает платформу во время запуска, поэтому подмодули тянем явно.
    python -m PyInstaller --noconfirm --clean --onefile --windowed --name ZapretPython `
        --add-data "webui;webui" `
        --collect-submodules webview.platforms `
        --collect-submodules webview.lib `
        --hidden-import pystray._win32 `
        --hidden-import PIL.Image `
        app.py
    Write-Host "Готово: $root\dist\ZapretPython.exe"
}
