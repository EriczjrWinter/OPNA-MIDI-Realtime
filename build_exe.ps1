param(
    [string]$Name = "OPNA-RT",
    [switch]$Console
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "python not found in PATH"
}
python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PyInstaller..."
    python -m pip install -q pyinstaller
}

$mode = if ($Console) { "--console" } else { "--windowed" }

$piArgs = @(
    "--noconfirm", "--clean", "--onefile", $mode,
    "--name", $Name,
    "--add-binary", "core\necopna_fmgen.dll;core",
    "--add-data", "ibgm_tables;ibgm_tables",
    "--add-data", "gbgm_tables;gbgm_tables",
    "--collect-data", "sounddevice",
    "--hidden-import", "vgm_capture",
    "app.py"
)

Write-Host "Building $Name ($mode)..."
python -m PyInstaller @piArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $PSScriptRoot "dist\$Name.exe"
if (Test-Path $exe) {
    $mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host "Done: $exe ($mb MB)"
} else {
    throw "EXE not generated"
}

