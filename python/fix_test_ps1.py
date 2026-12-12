from pathlib import Path
p = Path("ci/test.ps1")
t = """$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot\\..

# На этой машине `python` может быть 3.12 без pytest, а рабочая версия — через
# лаунчер `py`. Поэтому выбираем интерпретатор, у которого есть pytest.
$runners = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $runners += @(@('py', '-3')) }
if (Get-Command python -ErrorAction SilentlyContinue) { $runners += @(@('python')) }
if (Get-Command python3 -ErrorAction SilentlyContinue) { $runners += @(@('python3')) }

foreach ($runner in $runners) {
    $exe = $runner[0]
    $extra = @()
    if ($runner.Length -gt 1) { $extra = $runner[1..($runner.Length - 1)] }
    & $exe @extra -c 'import pytest' 2>$null
    if ($LASTEXITCODE -eq 0) {
        & $exe @extra -m pytest -q
        exit $LASTEXITCODE
    }
}

Write-Error 'Не найден интерпретатор с pytest. Установите: py -m pip install -e .[dev] (или pip install pytest ruff)'
exit 1
"""
p.write_text(t, encoding="utf-8", newline="\n")
print("test.ps1 rewritten")
