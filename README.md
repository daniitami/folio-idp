# Folio

A single-user Windows document review prototype. Double-click **Start Folio.cmd** to open the app at http://127.0.0.1:8765/ or reuse an existing instance. Keep Ollama running for field extraction. The app still offers OCR and manual entry if the model is unavailable.

## Review a file

1. Choose **Upload documents** and select one or more PDFs, PNGs or JPEGs. Choose English, Español or Español + English for each file. The last selection becomes the default in this browser. For images, check the preview and rotate left or right as needed. Cleanup is on by default for images. It reduces shadows, adjusts contrast and sharpens text in grayscale. Disable it to keep color. PDF uploads use the language setting without image adjustments.
2. Choose **Documents** to filter by status or search filenames and types.
3. Click a field value to highlight the first matching OCR text. Matches ignore case and whitespace. Repeated values can point to the wrong occurrence. A green mark indicates a text match only. An amber icon means the value needs manual checking.
4. Use **Products** to review or edit the description, code, quantity, unit price and amount for each product. Save or approve. Use **Fields → Rescan** to process an older file from its original. Reopen approved files first. Rescanning replaces previous edits and products after confirmation.
5. **Export** downloads JSON with the current fields and page text. Unsaved edits appear as a draft.

## Local development

The project uses Python 3.13, FastAPI, plain JavaScript and CSS, PostgreSQL 17, Tesseract with English data, and Ollama with `huihui_ai/qwen3.5-abliterated:9b`. For a fresh environment, create a virtual environment with `python -m venv .venv` and install the packages in requirements.txt. Set PG_BIN or TESSERACT_CMD for nonstandard installations.

From PowerShell in this directory, run one server process only.

```powershell
.\.venv\Scripts\python.exe server.py
```

Append `--sample` to generate a synthetic invoice when the database is empty. The browser uses port 8765. The isolated database starts automatically on port 55432. This project does not use the system PostgreSQL service. Stop a foreground server with Ctrl+C. The initial background server exits on sign-out. To stop the project database after the server exits, run `.\.venv\Scripts\python.exe idp.py stop`.

Run `.\.venv\Scripts\python.exe test_workflow.py -v` against the running server and Ollama to test a generated PDF, edits, conflict handling and approval. The test removes its own completed document. The older smoke.ps1 tests the standalone CLI.

## Scope and storage

Use trusted test files on a private machine. There is no user authentication, dedicated file sandbox or application-level encryption. Local processes can access the API. Keep it bound to loopback. PostgreSQL stores originals, page previews, OCR words and fields. The cluster, log and generated password files live under `%LOCALAPPDATA%\IDP-prototype`. Keep that directory private. Deleting a document removes its database records and has no undo.

The upload limit is 20 MiB per file, 15 pages per unlocked PDF or 25 megapixels per image. OCR covers all pages. The model receives up to the first 10,000 OCR characters arranged in visual rows. Check product quantities and totals manually, particularly on long tables and skewed photos.

Spanish and bilingual modes use spa.traineddata and eng.traineddata from the ignored .local/tessdata directory. On another machine, supply both models from Tesseract tessdata_fast. English-only mode uses the installed Tesseract data.
