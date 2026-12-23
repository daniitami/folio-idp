# Review and reporting

[Back to Folio](../README.md)

## Review a file

1. Choose **Upload documents** and select one or more PDFs, PNGs or JPEGs. Choose English, Español or Español + English for each file. The last selection becomes the default in this browser. For images, check the preview and rotate left or right as needed. Cleanup is on by default for images. It reduces shadows, adjusts contrast and sharpens text in grayscale. Disable it to keep color. PDF uploads use the language setting without image adjustments.
2. Choose **Documents** to filter by status or search filenames and types.
3. Click a field or product value to highlight its first OCR match. Check repeated values, missing matches and low scores against the page.
4. Use **Products** to review or edit the description, code, quantity, unit price and amount for each product. Save or approve. Use **Fields → Rescan** to process an older file from its original. Reopen approved files first. Rescanning replaces previous edits and products after confirmation.
5. **Export** downloads JSON with the current fields and page text. Unsaved edits appear as a draft.

## Semantic search

Typing in **Documents** filters filenames and document types immediately. Press **Enter** or select **Semantic search** to rank the saved fields, product details and OCR passages of documents in review or approved. You can search in English or Spanish. Use the status filter to narrow results. Choose **Clear search** to return to the full list.

The first query builds a local index, including older scans. Allow time for Ollama to load the model. Subsequent searches reuse encrypted embeddings until you save or rescan a document. Exact text appears first, then related passages with cosine similarity of at least 0.35. The threshold is a heuristic. Some relevant results may be missed. This is retrieval by meaning and does not calculate date ranges or answer questions about totals.

Each document appears once with an excerpt. Click the filename to open the matching page. **Saved details** means the match came from the filename, category, fields or products. If you edit a document or a queued scan finishes, search again for updated results.

## Contract summaries

Open **Summary** on a scanned document and choose **Summarize contract**. You can use this even if the document type was misclassified. The job runs in the background, so you can return later. Folio uses the OCR text rather than edited fields. The original, approval status and invoice data stay unchanged.

The local model summarizes in the document language. Folio keeps findings only when their quoted text occurs on the specified OCR page. Expand **Source** to see the quote and choose **Show page** to compare the scan. Repeated clauses, scan errors and context split across sections can affect the result. A matching quote does not establish that the model interpreted it correctly. Check terms against the original before relying on them.

**Regenerate summary** requests another pass. The last completed summary is included in JSON exports. Rescanning removes the old summary. If a job is interrupted, open **Summary** and try again. For model setup see the [quick start](../README.md#quick-start).

## Duplicate checks

Folio fingerprints the original bytes with SHA-256 before it queues a scan. Uploading the same file again, even under a different name or with different scan settings, returns the existing record. Use **Rescan** to change OCR settings. The migration indexes existing files without deleting or merging them. Sample files are checked separately.

For different scans, choose **Documents → Possible duplicates**. Folio compares saved invoices using English and Spanish labels. It ignores case, spacing and punctuation in vendor names and invoice numbers.

- The same vendor and invoice number trigger a warning even if the totals differ.
- If either number is missing, the same vendor and a matching parsed total trigger a warning unless known currencies or issue dates conflict. Two different invoice numbers can legitimately share a total.
- Open a match in a new tab to compare the pages. Save edits to update the list. **Approve** also checks your current edits against approved documents before committing. **Keep reviewing** leaves the records unchanged. **Approve anyway** records an override and includes both invoices in reports.

These checks can miss spelling differences or incorrect classifications. They cannot tell whether two similar invoices represent separate purchases.

## OCR confidence

The document score averages Tesseract's available word scores across all pages. Each field and product cell shows the rounded average for the words in its first text match. Scores update as you type. **Repeated** means there are multiple matches. **Check** flags scores below 80%. **No match** means the current value could not be located. An empty cell has no score.

The percentage describes recognition of the source text. A high score can still belong to the wrong field or line. Verify the amount and its meaning before approval. Older scans have no stored word scores. Rescan only if you are willing to replace the current edits. JSON exports include the document score and field and product match details under `ocr_confidence`.

## Approved invoices

Use **Invoice** or **Factura** as the document type. When you approve it, Folio writes the reviewed JSON and the invoice tables together in a single PostgreSQL transaction. The Fields tab shows the saved invoice number, total, line count and tax entry count. Reopen the document to correct a warning. Reopening removes it from current invoice reports until you approve it again.

- `documents` holds the current fields and items as JSONB, including custom fields and original number formatting.
- `invoices` has one row per approved invoice document. Use `document_id` to join it to `documents.id`, `invoice_items` and `taxes`. Approved overrides and previously approved copies can be counted twice.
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

Use standard labels such as Vendor, Invoice number, Issue date, Currency and Total, or Proveedor, Número de factura, Fecha de emisión, Moneda and Total a pagar. Unmapped labels stay in JSONB. Use ISO dates in `YYYY-MM-DD` format for clarity. Ambiguous dates in bilingual mode and ambiguous amounts like 1,234 stay null in the typed columns. Enter 1234 or 1,234.00 to specify one thousand two hundred thirty-four.
