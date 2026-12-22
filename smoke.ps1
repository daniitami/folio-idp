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

key = ingest(Path(sys.argv[1]))
with connect() as db:
    row = db.execute("SELECT extracted_text FROM ocr_results WHERE id=%s", (key,)).fetchone()
    db.execute("DELETE FROM ocr_results WHERE id=%s", (key,))
if row != ("Invoice 12345",):
    raise RuntimeError(f"Unexpected OCR result: {row!r}")
print("OCR and PostgreSQL round trip passed:", row[0])
'@
    $test | & .\.venv\Scripts\python.exe - $sample
    if ($LASTEXITCODE -ne 0) { throw "Smoke test failed" }
} finally {
    if (Test-Path -LiteralPath $sample) { Remove-Item -LiteralPath $sample }
    Pop-Location
}
