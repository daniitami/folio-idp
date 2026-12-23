<div align="center">
  <img src="docs/folio.svg" width="58" alt="">
  <h1>Folio</h1>
  <p><strong>Local document intelligence for English and Spanish paperwork</strong></p>
  <p>Windows · Tesseract OCR · Qwen via Ollama · PostgreSQL · <a href="LICENSE">MIT license</a></p>
  <p><a href="#quick-start">Quick start</a> &nbsp;·&nbsp; <a href="docs/review.md">Review &amp; SQL</a> &nbsp;·&nbsp; <a href="#semantic-search">Search</a> &nbsp;·&nbsp; <a href="#contract-summaries">Contracts</a> &nbsp;·&nbsp; <a href="docs/integrations.md">Integrations &amp; API</a> &nbsp;·&nbsp; <a href="docs/storage.md">Backups</a> &nbsp;·&nbsp; <a href="CONTRIBUTING.md">Contribute</a></p>
</div>

Folio turns scans into records you can check against the original page. Find a Spanish invoice with an English search, jump from a contract summary to the clause it quotes, or send approved line items to another app. OCR, AI inference and storage run on your Windows PC. You choose whether to enable outbound delivery.

![Folio review screen with the original document on the left and editable fields on the right](docs/review.png)

*Select an extracted value to highlight its source on the page. Correct it before approving the document.*

## From upload to approval

| Step | What Folio does |
| --- | --- |
| **Import** | Upload PDFs, PNGs or JPEGs. Rotate a photo, reduce shadows and preview the cleaned scan. |
| **Read** | Tesseract recognizes English, Spanish or both. A background queue processes uploads and resumes interrupted scans when Folio restarts. |
| **Classify** | Qwen suggests a document type such as invoice, receipt or contract. You can change it during review. |
| **Extract** | Get editable fields and product lines with codes, descriptions, quantities, unit prices and amounts. |
| **Check duplicates** | Identical uploads open the existing record. Different scans of a likely matching invoice trigger a [duplicate warning](docs/review.md#duplicate-checks) before approval. |
| **Check confidence** | See [OCR scores](docs/review.md#ocr-confidence) for the document, fields and product cells. Click a value to locate it on the page. A clear scan can still put a value in the wrong field. |
| **Review and approve** | Correct values, save a draft or export JSON. Approving an invoice saves the reviewed JSONB and relational records in one PostgreSQL transaction. |

For reporting, query vendors, invoices, taxes and line items directly. Reopening an invoice removes it from current reports until you approve it again. The version history keeps earlier reviews. [Explore the schema and a sample SQL query →](docs/review.md#approved-invoices)

## Semantic search

In **Documents**, enter a phrase in English or Spanish and press **Enter**. Folio ranks related passages in both languages, even when the words differ from your search. [How semantic search works](docs/review.md#semantic-search)

![Semantic search results with matching passages and source page numbers beneath each filename](docs/semantic-search.png)

*Read the matching passage in the results list, then select the filename to open its source page.*

## Contract summaries

Open a contract and choose **Summary → Summarize contract**. Folio groups findings by topic and links each one to a quotation from the scanned document. [How Folio checks quotations](docs/review.md#contract-summaries)

![Contract summary beside the original document, with an expanded source quotation and the matching text highlighted](docs/contract-summary.png)

*Expand **Source** and choose **Show page** to check the summary against the original wording.*

## Connect approved records to other apps

Open **Integrations → Set up simulator** to try a delivery on your PC. Select a document type, map reviewed fields to JSON keys and preview the result. Every connection starts paused.

![Folio Integrations dashboard with connection settings above the delivery queue](docs/integrations.png)

*See which connections are active and track each delivery through the queue.*

| Connection | When to use it |
| --- | --- |
| [Local simulator](docs/integrations.md#try-a-delivery-locally) | Test a mapping and follow a delivery through the queue without network traffic. |
| [HTTPS webhook](docs/integrations.md#send-to-a-webhook) | Send selected fields manually or automatically on future approvals. Track attempts, scheduled retries and corrections. |
| [Read-only REST API](docs/integrations.md#read-approved-data-on-this-pc) | Let a local client retrieve approved records through `GET /api/v1/documents` using a scoped bearer key. |

**CRM support** works through a compatible webhook receiver or a local client that reads the API. Folio has no built-in Salesforce, HubSpot or Zoho connector. An enabled webhook can send mapped data outside your PC. [Review the payload and retry rules](docs/integrations.md#delivery-and-corrections) before connecting a live system.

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
| Ollama · optional | The local Qwen chat model powers classification, extraction and summaries. Semantic search uses a separate embedding model. |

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

With Ollama running, use [Qwen3.5 9B](https://ollama.com/library/qwen3.5:9b) for classification, extraction and contract summaries. The second command installs the embedding model for semantic search.

```powershell
ollama pull qwen3.5:9b
ollama pull qwen3-embedding:0.6b
```

Folio defaults to `qwen3.5:9b`. To use a different installed chat model, put its Ollama tag in `.local/chat-model.txt` and restart Folio. Git ignores this local setting.

Folio sends up to the first 10,000 OCR characters for initial extraction to Ollama at `127.0.0.1:11434`. Search and contract summaries process all readable pages in sections. Check every page of longer documents before approval. Folio never pulls models automatically.

</details>

### 3. Try the sample

```powershell
.\.venv\Scripts\python.exe -s server.py --sample
```

Open [Folio on this PC](http://127.0.0.1:8765/). Folio creates a [sample invoice](example.py) only when the database is empty. Compare the extracted fields with the original, make any corrections and approve the invoice to see its saved summary. Folio excludes built-in samples from integrations. To try the queue without uploading a file, enable a local simulator and choose **Run test**.

For everyday use, double-click **Start Folio.cmd**. Run one server at a time. Press **Ctrl+C** in its terminal to stop it. To stop the database afterward, run `.\.venv\Scripts\python.exe idp.py stop`.

## Before using real documents

- Use trusted files up to **20 MiB** each. Folio accepts unlocked PDFs up to **15 pages** and PNG or JPEG images up to **25 megapixels**.
- Windows protects originals, previews, OCR data and database passwords with DPAPI. Extracted fields and invoice tables remain readable in PostgreSQL. JSON exports can contain sensitive text.
- Daily backups depend on the original Windows profile. See [storage and recovery](docs/storage.md) before moving data, deleting a profile or upgrading.

## Get involved

Found a tricky invoice layout? [Open an issue](https://github.com/daniitami/folio-idp/issues) with a **fictional example** and the result you expected. Please keep customer data out of public issues and pull requests. The [contributor guide](CONTRIBUTING.md) covers the code layout and tests.

Folio is released under the [MIT License](LICENSE). Third-party software, OCR language data and model weights have their own licenses.
