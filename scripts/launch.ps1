$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUTF8 = '1'

function Test-ToolkitModules {
    param([string]$Exe)
    & $Exe -c "import pypdf, fpdf" 2>$null
    return $LASTEXITCODE -eq 0
}

$venv = Join-Path $root '.venv\Scripts\python.exe'
$exe = $null

if (Test-Path $venv) {
    $exe = $venv
}

$base = $null
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCmd) {
    $base = $pythonCmd.Source
} else {
    $pyCmd = Get-Command py -ErrorAction SilentlyContinue
    if ($pyCmd) {
        $base = $pyCmd.Source
    }
}

if (-not $exe -and $base -and (Test-ToolkitModules $base)) {
    $exe = $base
}

if (-not $exe) {
    if (-not (Test-Path $venv)) {
        if (-not $base) {
            Write-Host "Python 3.10+ was not found. Install Python from python.org and try again."
            exit 1
        }
        Write-Host "Creating local virtual environment (.venv)..."
        & $base -m venv .venv
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Could not create .venv."
            exit $LASTEXITCODE
        }
    }
    $exe = $venv
}

if (-not (Test-ToolkitModules $exe)) {
    Write-Host "Installing Python dependencies from requirements.txt..."
    & $exe -m pip install -r (Join-Path $root 'requirements.txt')
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Dependency installation failed. Check the network connection and try again."
        exit $LASTEXITCODE
    }
}

& $exe -m me130_grading @args
exit $LASTEXITCODE
