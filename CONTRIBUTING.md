# Contributing to Folio

Start with the [Windows setup](README.md#quick-start). Use a dedicated Windows profile for testing if you keep real documents in Folio. Checkouts under the same profile share the database in `%LOCALAPPDATA%\IDP-prototype`.

## Where to start

| Area | Files |
| --- | --- |
| Navigation, review and image controls | [web/app.js](web/app.js), [web/review.js](web/review.js), [web/scan.js](web/scan.js) |
| OCR and field extraction | [pipeline.py](pipeline.py), [worker.py](worker.py) |
| Semantic retrieval and contract summaries | [semantic.py](semantic.py), [contracts.py](contracts.py), [web/intelligence.js](web/intelligence.js) |
| HTTP API and database startup | [server.py](server.py), [idp.py](idp.py) |
| Integrations and delivery | [integration_api.py](integration_api.py), [integrations.py](integrations.py), [integrations.sql](integrations.sql), [webhooks.py](webhooks.py), [web/integrations.js](web/integrations.js) |
| Invoice approval and parsing | [accounting.py](accounting.py), [accounting.sql](accounting.sql), [invoice_values.py](invoice_values.py) |
| Document protection and recovery | [protection.py](protection.py), [storage.py](storage.py), [backups.py](backups.py) |

## Test a change

Folio serves HTML, CSS and JavaScript directly without a build step. For a quick check with Folio's initialized PostgreSQL cluster running, run the offline tests. They require neither Ollama nor the web server.

```powershell
.\.venv\Scripts\python.exe -s -m unittest -q test_security test_accounting test_duplicates test_intelligence test_integrations
```

For the full suite, start Folio and Ollama, make sure both configured models and both OCR languages are available, then open a second PowerShell window in the repository. The semantic search test indexes the current library locally. The inbox payload test checks the HTML and linked static assets against a 34 KB compressed transfer budget.

```powershell
.\.venv\Scripts\python.exe -s -m unittest -v test_security test_accounting test_duplicates test_intelligence test_integrations test_workflow
```

The workflow tests create and remove synthetic documents. Security events remain. Database unit tests share a temporary schema per class and roll back to a savepoint after each test. With Node.js available, run `node test_confidence.js` for the browser's OCR matching logic. Run `.\smoke.ps1` for a separate OCR and PostgreSQL check.

Integration tests mock webhook traffic and roll back their schema. Pause automatic webhooks before running the live workflow suite. It skips synthetic approvals when automatic webhooks are enabled.

## Share a fix

1. Reproduce the issue with fictional data. [example.py](example.py) generates a sample invoice. For Spanish OCR, see the rotated image in [test_workflow.py](test_workflow.py).
2. Add a focused test when possible. Explain the expected behavior and what changed.
3. Open a pull request with your test results. For UI changes, include a screenshot with synthetic data.

Never post real invoices, backups, credentials, personal paths or raw OCR from customer documents. If you find a security issue, avoid posting sensitive details in public.
