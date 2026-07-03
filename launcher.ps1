Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = $PSScriptRoot

function Test-VenvHealthy {
    param([string]$Root)
    $py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path $py)) { return $false }
    try {
        $exe = & $py -c "import sys; print(sys.executable)" 2>$null
        if (-not $exe) { return $false }
        if ($exe -notlike "$Root*") { return $false }
        & $py -m pip --version 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function New-ProjectVenv {
    param([string]$Root)
    $venv = Join-Path $Root '.venv'
    if (Test-Path $venv) {
        Write-Host 'Recreating broken .venv ...'
        Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction SilentlyContinue
    }
    python -m venv $venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not (Test-VenvHealthy -Root $PSScriptRoot)) {
    New-ProjectVenv -Root $PSScriptRoot
}

$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
# 必须用 python -m pip，勿直接调 pip.exe（搬目录后 pip.exe 会指向旧路径）
& $py -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host 'pip install failed, recreating venv and retrying...'
    New-ProjectVenv -Root $PSScriptRoot
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& $py -m gui
exit $LASTEXITCODE
