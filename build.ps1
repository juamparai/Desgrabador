$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$python = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No se encontro venv\Scripts\python.exe" }

function Invoke-NativeOK {
    param([scriptblock]$Body)
    $ErrorActionPreference = "Continue"
    try { & $Body } finally { $ErrorActionPreference = "Stop" }
    if ($LASTEXITCODE -ne 0) { throw "Comando fallo con codigo $LASTEXITCODE" }
}

Invoke-NativeOK { & $python -m pip install -r (Join-Path $root "requirements.txt") }

Invoke-NativeOK {
    & $python -m PyInstaller --noconfirm --clean --windowed --onedir `
        --name Desgrabador `
        --distpath (Join-Path $root "dist") `
        --workpath (Join-Path $root "build") `
        --specpath $root `
        (Join-Path $root "app.py")
}

Write-Host ""
Write-Host "Ejecutable en: $root\dist\Desgrabador\Desgrabador.exe"
Write-Host "El modelo medium (~1.5 GB) se descarga la 1era vez en dist\Desgrabador\modelos\"
