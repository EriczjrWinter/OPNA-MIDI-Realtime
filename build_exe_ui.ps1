param([string]$Name = "OPNA-RT-UI")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) { python -m pip install -q pyinstaller }
python -m PyInstaller --noconfirm --clean --onefile --windowed --name $Name `
  --add-binary "core\necopna_fmgen.dll;core" `
  --add-data "ibgm_tables;ibgm_tables" `
  --add-data "gbgm_tables;gbgm_tables" `
  --add-data "fonts;fonts" `
  --collect-all sounddevice `
  --hidden-import sounddevice `
  --hidden-import vgm_capture `
  --hidden-import vgm_writer `
  ui_visualizer.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$exe = Join-Path $PSScriptRoot "dist\$Name.exe"
$mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host "Done: $exe ($mb MB)"



