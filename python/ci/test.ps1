$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

# `python` can be an old interpreter without pytest: try the `py` launcher first.
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c "import pytest" 2>$null
    if ($LASTEXITCODE -eq 0) { & py -3 -m pytest -q; exit $LASTEXITCODE }
}
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python -c "import pytest" 2>$null
    if ($LASTEXITCODE -eq 0) { & python -m pytest -q; exit $LASTEXITCODE }
}
Write-Error 'pytest not found. Install dev deps: py -m pip install -e .[dev] (or pip install pytest ruff)'
exit 1
