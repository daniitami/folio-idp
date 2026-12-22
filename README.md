# Folio

A local Windows document review prototype. Double-click **Start Folio.cmd** to start the server and open Folio. When the server is running, you can also open or bookmark http://127.0.0.1:8765/. Keep Ollama running for field extraction. OCR and manual entry remain available if the model is unavailable.

## Local access

Folio opens directly without sign-in. Any user or program on this computer can read, export, upload, edit, approve, rescan and delete documents while the server is running. New actions from the workspace are recorded as `local` in the audit log. They cannot be attributed to individual users.

Use Folio on a trusted computer. The server listens on loopback and checks the host, browser origin and write headers. Global limits are 360 reads and 90 writes per minute. Do not forward its port or expose it through a public reverse proxy.

## Protected storage and backup recovery

Folio encrypts originals, preview images, raw OCR text and word coordinates, CLI OCR results and database passwords using current-user DPAPI. Filenames, reviewed and extracted fields, versioned JSON, invoice data and audit metadata remain readable to the database for queries. Local exports, temporary files, existing database logs and pre-migration disk remnants can contain plaintext. Use full-disk encryption and protect the Windows profile. Do not revert to old code against this migrated database.

Folio creates a verified encrypted pg_dump archive on first startup each UTC day and checks hourly while running. It keeps seven daily archives in `%LOCALAPPDATA%\IDP-prototype\backups`. Manual and pre-migration archives remain until explicitly removed. Deleting a document does not remove it from older archives. These are local recovery copies. They do not cover loss of the device or Windows profile. The original Windows profile and its DPAPI keys are required even for the protected document bytes inside an exported database dump.

To create a manual backup and verify an archive, run the following under the same Windows account. The database must be running for a new backup.

```powershell
$python = ".\.local\python-31411\tools\python.exe"
& $python -s backups.py
$archive = Get-ChildItem "$env:LOCALAPPDATA\IDP-prototype\backups\*.folio" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
& $python -s backups.py --verify $archive.FullName
```

For recovery, use `backups.py --export <archive.folio> --output <new-private-path.dump>` under the same profile. This creates a sensitive, unwrapped PostgreSQL archive. Restore with pg_restore into a separate empty database, check the records before switching over and secure the recovery file. Verification checks integrity and parses the full archive without restoring it.

## Review a file

1. Choose **Upload documents** and select one or more PDFs, PNGs or JPEGs. Choose English, Español or Español + English for each file. The last selection becomes the default in this browser. For images, check the preview and rotate left or right as needed. Cleanup is on by default for images. It reduces shadows, adjusts contrast and sharpens text in grayscale. Disable it to keep color. PDF uploads use the language setting without image adjustments.
2. Choose **Documents** to filter by status or search filenames and types.
3. Click a field value to highlight the first matching OCR text. Matches ignore case and whitespace. Repeated values can point to the wrong occurrence. A green mark indicates a text match only. An amber icon means the value needs manual checking.
4. Use **Products** to review or edit the description, code, quantity, unit price and amount for each product. Save or approve. Use **Fields → Rescan** to process an older file from its original. Reopen approved files first. Rescanning replaces previous edits and products after confirmation.
5. **Export** downloads JSON with the current fields and page text. Unsaved edits appear as a draft.

## Approved invoices

Use **Invoice** or **Factura** as the document type. When you approve it, Folio writes the reviewed JSON and the invoice tables together in a single PostgreSQL transaction. The Fields tab shows the saved invoice number, total, line count and tax entry count. Reopen the document to correct a warning. Reopening removes it from current invoice reports until you approve it again.

- `documents` holds the current fields and items as JSONB, including custom fields and original number formatting.
- `invoices` has one row per approved invoice document. Use `document_id` to join it to `documents.id`, `invoice_items` and `taxes`. A second upload of the same invoice is a separate document and can be counted twice.
- `vendors` matches names ignoring case and extra whitespace. Within a vendor, `products` matches by SKU or falls back to description when there is no SKU. Without a vendor, product matching is limited to that document. Unreferenced catalog entries are removed when an invoice leaves the active set. Each line keeps its own description, quantity, unit and prices.
- `taxes` stores individual tax fields such as Tax, IVA, ITBIS and VAT. A summary and a breakdown can coexist. Use `invoices.tax_total` for totals. Rates alone do not imply an amount.
- `document_versions` stores field and product snapshots. `audit_logs` records the event and timestamp for each snapshot. History starts at migration for pre-existing records. Imported invoices have a null approval time. Permanent deletion also removes that document's history.

The first startup after upgrading imports the current records automatically. The sample is tagged separately. Exclude it from business reports and group totals by currency.

```sql
SELECT i.document_id, v.name AS vendor, i.invoice_number, i.issue_date,
       i.currency, i.subtotal, i.tax_total, i.total, i.warnings
FROM invoices i LEFT JOIN vendors v ON v.id = i.vendor_id
WHERE NOT i.is_sample
ORDER BY i.issue_date DESC NULLS LAST;
```

Use standard labels such as Vendor, Invoice number, Issue date, Currency and Total, or Proveedor, Número de factura, Fecha de emisión, Moneda and Total a pagar. Unmapped labels stay in JSONB. Use ISO dates such as 2026-12-01 for clarity. Ambiguous dates in bilingual mode and ambiguous amounts like 1,234 stay null in the typed columns. Enter 1234 or 1,234.00 to specify one thousand two hundred thirty-four.

## Local development

This installation uses project-local Python 3.14.11 (pip 26.3.1) and PostgreSQL 17.12. The launcher prefers `.local\python-31411\tools` and the database manager prefers `.local\pg-17.12\pgsql\bin`. These binaries are ignored by Git. On a fresh checkout use a patched Python 3.14 virtual environment in .venv and a patched PostgreSQL 17 installation, then install requirements.txt. Substitute the virtual environment Python in the commands below. Set PG_BIN or TESSERACT_CMD for nonstandard installations. Tesseract with English data and Ollama with `huihui_ai/qwen3.5-abliterated:9b` are local prerequisites.

From PowerShell in this directory, run one server process only.

```powershell
.\.local\python-31411\tools\python.exe -s server.py
```

Append `--sample` to generate a synthetic invoice when the database is empty. The isolated database starts automatically on port 55432. This project does not use the system PostgreSQL service. Stop a foreground server with Ctrl+C. To stop the project database after the server exits, run `.\.local\python-31411\tools\python.exe idp.py stop`.

Run `.\.local\python-31411\tools\python.exe -s -m unittest -v test_security test_accounting test_workflow` under the same profile with the server and Ollama running. Workflow tests use synthetic uploads and remove their own documents. Security events remain. Accounting tests use a temporary schema rolled back after each test. The smoke.ps1 script tests standalone CLI OCR.

## Scope and storage

Use trusted files. Uploaded bytes go through the Windows antimalware interface (AMSI) before parsing. Detection depends on the configured provider. Image processing, PDF parsing and OCR run in isolated Python processes inside Windows jobs with time, memory and process-count limits. They still have Windows user permissions and are not a filesystem or network sandbox. The model receives untrusted text, has no tool access and returns a validated schema. Check every field before approval. The cluster and credentials live under `%LOCALAPPDATA%\IDP-prototype`.

The upload limit is 20 MiB per file, 15 pages per unlocked PDF or 25 megapixels per image. OCR covers all pages. The model receives up to the first 10,000 OCR characters arranged in visual rows. Check product quantities and totals manually, particularly on long tables and skewed photos.

Spanish and bilingual modes use spa.traineddata and eng.traineddata from the ignored .local/tessdata directory. On another machine, supply both models from Tesseract tessdata_fast. English-only mode uses the installed Tesseract data.
