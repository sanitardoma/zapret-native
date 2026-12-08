<#
.SYNOPSIS
Публикация репозитория на GitHub: git + gh, или ручная инструкция.

.EXAMPLE
.\publish-github.ps1 -Owner myname -Repo zapret-native
.\publish-github.ps1 -Owner myname -Release
#>
param(
    [string]$Owner = "sanitardoma",
    [string]$Repo = "zapret-native",
    [switch]$Private,
    [switch]$Release,
    [string]$Token = $env:GITHUB_TOKEN
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $MyInvocation.MyCommand.Path)
$version = (Select-String -Path '.\native\src\Engine.cs' -Pattern 'Version = "([0-9.]+)"').Matches[0].Groups[1].Value
$git = Get-Command git -ErrorAction SilentlyContinue
$gh = Get-Command gh -ErrorAction SilentlyContinue

if (-not $git) {
    Write-Host 'Git не найден.' -ForegroundColor Yellow
    Write-Host 'Установите Git for Windows (https://git-scm.com/download/win) и запустите снова.'
    Write-Host 'Либо загрузите папку вручную: см. PUBLISH.md, способ А.'
    exit 2
}

if ($Owner) {
    $slug = "$Owner/$Repo"
    Get-ChildItem -Filter '*.md' -Recurse | ForEach-Object {
        $text = Get-Content $_.FullName -Raw -Encoding UTF8
        $fixed = $text.Replace('USER/REPO', $slug)
        if ($fixed -ne $text) { [IO.File]::WriteAllText($_.FullName, $fixed, (New-Object Text.UTF8Encoding($false))) }
    }
}

if (-not (Test-Path '.git')) {
    git init -b main | Out-Null
}
git add -A
$name = (git config user.name)
$email = (git config user.email)
if (-not $name) { $name = "ZapretNative" }
if (-not $email) { $email = "zapretnative@users.noreply.github.com" }
git -c user.name="$name" -c user.email="$email" commit -m "ZapretNative $version" | Out-Null
Write-Host "Коммит создан: $version" -ForegroundColor Green

if (-not $gh) {
    Write-Host 'gh (GitHub CLI) не найден — создайте репозиторий вручную и выполните:' -ForegroundColor Yellow
    Write-Host "  git remote add origin https://github.com/<owner>/$Repo.git"
    Write-Host "  git push -u origin main"
    exit 3
}

$auth = & gh auth status 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Нужна авторизация GitHub CLI: gh auth login' -ForegroundColor Yellow
    exit 4
}
$visibility = if ($Private) { '--private' } else { '--public' }
& gh repo create $Repo $visibility --source . --push --description "Нативная оболочка обхода DPI для Windows: zapret, VPN INCY и Telegram tg-ws-proxy"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& gh repo edit --add-topic zapret --add-topic dpi-bypass --add-topic windows --add-topic wpf --add-topic vpn --add-topic telegram --add-topic tg-ws-proxy --add-topic discord

if ($Release) {
    $zip = Get-ChildItem '.\dist\ZapretNative-*.zip' | Sort-Object Name -Descending | Select-Object -First 1
    if ($zip) {
        & gh release create "v$version" $zip.FullName --title "ZapretNative $version" --notes-file CHANGELOG.md
    }
}
Write-Host 'Готово.' -ForegroundColor Green