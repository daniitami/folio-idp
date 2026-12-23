# Local access, storage and recovery

[Back to Folio](../README.md)

## Local access

Folio opens directly without sign-in. Any user or program on this computer can read, export, upload, edit, approve, rescan and delete documents while the server is running. New actions from the workspace are recorded as `local` in the audit log. They cannot be attributed to individual users.

Use Folio on a trusted computer. The server listens on loopback and checks the host, browser origin and write headers. Global limits are 360 reads and 90 writes per minute. Do not forward its port or expose it through a public reverse proxy.

## Protected storage and backup recovery

Local workspace access includes integration management. Anyone with access to Folio can configure an external destination. Only [the integration API](integrations.md) requires a bearer key. Outbound webhook URLs, bearer credentials and returned record IDs use current-user DPAPI. Connection names, hostnames, mappings, delivery status and activity messages are readable in PostgreSQL. Restoring a backup can restore enabled webhooks, pending deliveries and older key digests. Keep the machine offline during recovery and review connections and rotate keys before reconnecting.

Folio stores the search index (including excerpts and vectors) and contract summaries under current-user DPAPI in PostgreSQL. Search compares vectors in memory. It requires no PostgreSQL extension. The app sends search phrases, relevant document text and saved fields to the local Ollama service. It does not save queries in the database. Deleting a document removes both derived records from the active database.

Folio encrypts originals, preview images, raw OCR text and word coordinates, CLI OCR results and database passwords using current-user DPAPI. Filenames, reviewed and extracted fields, versioned JSON, invoice data and audit metadata remain readable to the database for queries. Local exports, temporary files, existing database logs and pre-migration disk remnants can contain plaintext. Use full-disk encryption and protect the Windows profile. Do not revert to old code against this migrated database.

Folio creates a verified encrypted pg_dump archive on first startup each UTC day and checks hourly while running. It keeps seven daily archives in `%LOCALAPPDATA%\IDP-prototype\backups`. Manual and pre-migration archives remain until explicitly removed. Deleting a document does not remove it from older archives. These are local recovery copies. They do not cover loss of the device or Windows profile. The original Windows profile and its DPAPI keys are required even for the protected document bytes inside an exported database dump.

To create a manual backup and verify an archive, run the following under the same Windows account. The database must be running for a new backup.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -s backups.py
$archive = Get-ChildItem "$env:LOCALAPPDATA\IDP-prototype\backups\*.folio" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
& $python -s backups.py --verify $archive.FullName
```

For recovery, use `backups.py --export <archive.folio> --output <new-private-path.dump>` under the same profile. This creates a sensitive, unwrapped PostgreSQL archive. Restore with pg_restore into a separate empty database, check the records before switching over and secure the recovery file. Verification checks integrity and parses the full archive without restoring it.

## Scope and storage

Use trusted files. Uploaded bytes go through the Windows antimalware interface (AMSI) before parsing. Detection depends on the configured provider. Image processing, PDF parsing and OCR run in isolated Python processes inside Windows jobs with time, memory and process-count limits. They still have Windows user permissions and are not a filesystem or network sandbox. The model receives untrusted text, has no tool access and returns a validated schema. Check every field before approval. The cluster and credentials live under `%LOCALAPPDATA%\IDP-prototype`.

The upload limit is 20 MiB per file, 15 pages per unlocked PDF or 25 megapixels per image. OCR covers all pages. Initial extraction receives up to the first 10,000 OCR characters arranged in visual rows. Search and contract summaries process longer documents in sections. Check product quantities and totals manually, particularly on long tables and skewed photos.
