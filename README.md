<div align="center">
  <img src="docs/folio.svg" width="58" alt="">
  <h1>Folio</h1>
  <p><strong>Turn scanned invoices into PostgreSQL records you can check against the page.</strong></p>
  <p>Windows · English &amp; Español · Local AI · <a href="LICENSE">MIT license</a></p>
  <p><a href="#quick-start">Quick start</a> &nbsp;·&nbsp; <a href="docs/review.md">Review &amp; SQL</a> &nbsp;·&nbsp; <a href="docs/storage.md">Backups</a> &nbsp;·&nbsp; <a href="CONTRIBUTING.md">Contribute</a></p>
</div>

Folio reads PDFs and photos on your PC. Tesseract finds the text, Qwen suggests fields and line items through Ollama, and you decide what to approve. Click an invoice number to see where it came from. Open **Products** to check quantities, prices and totals.

![Folio showing the sample Meridian invoice with INV-2026-1048 highlighted beside its editable invoice number](docs/review.png)

*Try it with the [synthetic Meridian invoice](example.py). The screenshot shows reviewed example values. Your model's first pass may differ.*

## From photo to approved invoice

| Step | What you can do |
| --- | --- |
| **Prepare** | Rotate a sideways photo, reduce shadows and preview the result. Choose English, Spanish or both for each file. |
| **Check** | Review OCR confidence for fields and products. Compare repeated values and low scores with the original page. |
| **Correct** | Edit labels, add a missing product or fix an SKU. Save a draft, export JSON or rescan the original. |
| **Approve** | Set the type to **Invoice** or **Factura**. Folio writes reviewed JSONB and relational invoice records in one transaction. |

Folio skips identical uploads and [flags potential duplicate invoices](docs/review.md#duplicate-checks) before approval. [OCR confidence](docs/review.md#ocr-confidence) helps you find text worth checking. You still decide whether the value belongs in that field.

## Search by meaning and review contracts

In **Documents**, type a phrase like *fuel purchases* and press **Enter** or choose **Semantic search**. Folio can find a Spanish invoice for *gas licuado de petróleo* even if the English words never appear. Results show a matching passage. Select a filename to open its source page.

Open a contract and choose **Summary → Summarize contract** to review parties, dates, payment terms, obligations, renewal and termination. Expand a source to read its OCR quotation and jump to the page. [See how search and summaries work](docs/review.md#semantic-search).

## Invoice reporting

Reopening an invoice removes it from current reports until you approve it again. Custom fields stay in JSONB. See [how vendors, taxes and line items are stored](docs/review.md#approved-invoices) for a reporting query and examples in both languages.

## Connect approved documents

Open **Integrations → Set up simulator** to try a delivery entirely on your PC. Map reviewed values to JSON fields, preview a record, then send it manually or queue future approvals. Track retries and corrections in the delivery queue.

To connect another app, choose an **HTTPS webhook** or the **read-only local API**. All connections start paused. An enabled webhook can send the approved fields you select outside your PC. [See setup, example payloads and recovery](docs/integrations.md).

## Quick start

Folio is a Windows prototype for a trusted PC. It runs a local web app and a separate PostgreSQL cluster. You can use OCR and enter fields manually without Ollama.

> [!IMPORTANT]
> Folio has **no sign-in**. Anyone or any program on the same computer can read, change or delete documents while the server runs. Keep the app on loopback. Never expose it through a public proxy or port forward.

### 1. Prepare Windows

| Component | Setup |
| --- | --- |
| Python 3.14 | Install Python with the Windows `py` launcher. |
| PostgreSQL 17 | Install the server and command-line tools. Folio starts its own cluster on port `55432`. |
| Tesseract OCR | Install Tesseract with English language data. See below for Spanish. |
| Ollama · optional | The local Qwen chat model powers extraction and summaries. Semantic search uses a separate embedding model. |

If PostgreSQL or Tesseract is installed outside its default location, set `PG_BIN` to the PostgreSQL **bin directory** or `TESSERACT_CMD` to the full path of **tesseract.exe** before launching Folio.

### 2. Set up the project

Run these commands in PowerShell.

```powershell
git clone https://github.com/daniitami/folio-idp.git
Set-Location folio-idp
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

<details>
<summary><strong>Enable Spanish or bilingual OCR</strong></summary>

Create `.local\tessdata` in the project folder. Place both [spa.traineddata](https://github.com/tesseract-ocr/tessdata_fast/blob/main/spa.traineddata) and [eng.traineddata](https://github.com/tesseract-ocr/tessdata_fast/blob/main/eng.traineddata) there. Use the raw files from Tesseract's `tessdata_fast` repository. Choose **Español** or **Español + English** when uploading. English-only OCR uses your Tesseract installation's data.

</details>

<details>
<summary><strong>Enable local AI extraction, summaries and semantic search</strong></summary>

With Ollama running, fetch the models for the features you want. These commands download model weights separately from Folio.

```powershell
ollama pull huihui_ai/qwen3.5-abliterated:9b
ollama pull qwen3-embedding:0.6b
```

Folio sends up to the first 10,000 OCR characters for initial extraction to Ollama at `127.0.0.1:11434`. Search and contract summaries process all readable pages in sections. Check every page of longer documents before approval. Folio never pulls models automatically.

</details>

### 3. Try the sample

```powershell
.\.venv\Scripts\python.exe -s server.py --sample
```

Open [Folio on this PC](http://127.0.0.1:8765/). The sample is created only when the database is empty. Check the three product lines and the **$7,350.00** total, then approve the invoice to see its saved summary.

For everyday use, double-click **Start Folio.cmd**. Run one server at a time. Press **Ctrl+C** in its terminal to stop it. To stop the database afterward, run `.\.venv\Scripts\python.exe idp.py stop`.

## Before using real documents

- Use trusted files up to **20 MiB** each. Folio accepts unlocked PDFs up to **15 pages** and PNG or JPEG images up to **25 megapixels**.
- Windows protects originals, previews, OCR data and database passwords with DPAPI. Extracted fields and invoice tables remain readable in PostgreSQL. JSON exports can contain sensitive text.
- Daily backups depend on the original Windows profile. See [storage and recovery](docs/storage.md) before moving data, deleting a profile or upgrading.

## Get involved

Found a tricky invoice layout? [Open an issue](https://github.com/daniitami/folio-idp/issues) with a **fictional example** and the result you expected. Please keep customer data out of public issues and pull requests. The [contributor guide](CONTRIBUTING.md) covers the code layout and tests.

Folio is released under the [MIT License](LICENSE). Third-party software, OCR language data and model weights have their own licenses.
