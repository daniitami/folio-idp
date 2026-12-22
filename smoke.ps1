$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$sample = Join-Path ([IO.Path]::GetTempPath()) ("idp-" + [guid]::NewGuid() + ".png")
Push-Location $PSScriptRoot
try {
    $bitmap = [Drawing.Bitmap]::new(900, 150)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $font = [Drawing.Font]::new("Arial", 42)
    try {
        $graphics.Clear([Drawing.Color]::White)
        $graphics.DrawString("Invoice 12345", $font, [Drawing.Brushes]::Black, 40, 35)
        $bitmap.Save($sample, [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $font.Dispose()
        $bitmap.Dispose()
    }
    $test = @'
import sys
from pathlib import Path
from idp import connect, ingest
from protection import unseal

key = ingest(Path(sys.argv[1]))
with connect() as db:
    row = db.execute("SELECT protected_text FROM ocr_results WHERE id=%s", (key,)).fetchone()
    db.execute("DELETE FROM ocr_results WHERE id=%s", (key,))
if unseal(row[0], "cli-ocr") != b"Invoice 12345":
    raise RuntimeError("Unexpected OCR result")
print("OCR and PostgreSQL round trip passed")
'@
    $python = if (Test-Path .\.local\python-31411\tools\python.exe) {'.\.local\python-31411\tools\python.exe'} else {'.\.venv\Scripts\python.exe'}
    $test | & $python - $sample
    if ($LASTEXITCODE -ne 0) { throw "Smoke test failed" }
} finally {
    if (Test-Path -LiteralPath $sample) { Remove-Item -LiteralPath $sample }
    Pop-Location
}
