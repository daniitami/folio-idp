# Connect approved records

[Back to Folio](../README.md)

## Try a delivery locally

1. Open **Integrations → Set up simulator**. Give it a name and leave **Manual only** selected.
2. Choose invoices, receipts, contracts or all document types. Remove fields you do not need, rename the destination keys and choose **Save paused**.
3. Use **Preview** to inspect a mapped record before enabling. Only current approvals qualify. Folio's built-in sample is excluded.
4. Choose **Enable → Run test** for a fictional event. This works even in an empty library. For an actual approved record, choose **Preview & send → Simulate delivery**.
5. Check **Delivery queue**, **External records** and **Recent activity**. The simulator returns a fictional ID without connecting to a network.

To automate future approvals, pause the connection, choose **Edit → On future approvals**, save and enable it again. Existing approvals and approvals made while paused require manual delivery. Pausing stops new claims. Requests already in flight can finish and waiting jobs resume when re-enabled. Editing a paused connection puts waiting jobs into **Requires review**. Use **Review retry** to inspect the new mapping before sending.

## Mapping and scope

Each destination name must be unique. Use up to 64 letters, digits or underscores, starting with a letter or underscore. Invoice sources include vendor, invoice number, issue and due dates, bill-to, currency, subtotal, tax total, total and product lines. English and Spanish labels use the [same rules as invoice reporting](../invoice_values.py). Dates are ISO dates and amounts are decimal strings. Missing or unparseable values become JSON null.

Use **Custom label** for a specific reviewed field such as *RNC*. It matches the first label ignoring case and outer spaces, preserving its reviewed value. **All reviewed fields** includes every label and value. **All product lines** includes each reviewed code, description, quantity, unit price and amount as entered. Treat those options and the filename as potentially sensitive. Scope follows the reviewed document type. Check it before approval.

## Send to a webhook

Choose **New connection → HTTPS webhook**. Enter a public HTTPS URL on port 443 and optionally the bearer token expected by your receiver. Only the hostname is displayed after saving. To change the URL, create another connection. A test posts a fictional `folio.test` event with the configured credentials to that destination. Use a test endpoint first. Never put credentials in a connection name or a field label.

Folio posts JSON with `Content-Type: application/json`, an `Idempotency-Key` matching the event ID and, if configured, `Authorization: Bearer <token>`. For example, a receiver with two mapped fields might get this event.

```json
{
  "event": "document.approved",
  "event_id": "768221a02dbb433391440163f937f360",
  "document_id": "a8df365a-3d60-4bf7-b432-b7d4eb40e432",
  "version": 2,
  "data": {
    "supplier": "Example",
    "invoice_total": "25.00"
  }
}
```

Return a 2xx status to acknowledge receipt. Optionally provide an `X-Record-ID` response header of up to 128 letters, digits, periods, underscores, hyphens or colons. Folio reuses that ID as `external_id` on later `document.updated` events. Response bodies are ignored. Redirects are never followed. DNS addresses are checked before each connection and private or local addresses are rejected.

## Delivery and corrections

Folio records automatic jobs in the approval transaction. One connection can queue a document version once. The worker runs while Folio is open. It checks approval, version, scope and connection settings again before sending. Temporary network failures, HTTP 408, 425, 429 and 5xx responses trigger retries after 30 seconds, 2 minutes, 10 minutes and 1 hour. The fifth failed attempt marks the job **Failed**. Other rejected requests need review. Check the receiver before retrying an uncertain result.

Use the event ID to deduplicate deliveries and the stable document ID to create or update the record on the receiver. Ignore older versions. A crash after the remote service accepts a request can cause a replay. On restart Folio reschedules interrupted jobs using the same event ID. Run a single Folio server. A receiver must support idempotent writes to avoid repeated side effects.

Reopening a document cancels its waiting jobs, hides it from the read API and flags existing external links for review. Reapproval can send a correction if the new type still matches. Reopening, deleting or changing scope never retracts data already sent. Deleting a connection removes its queue, history, credentials and record links. Deleting a document removes its local delivery history and links. Recreating a connection loses its duplicate history.

## Read approved data on this PC

Select **Read-only API**, set the scope and mapping, then save. Choose **Generate key**, store it securely and **Enable** the connection. The key appears once. Folio stores its SHA-256 digest. **Rotate key** replaces it immediately and **Revoke** pauses access. An enabled key covers existing and future approved records matching the current scope.

For a local client that already has the key in its environment, this PowerShell example reads one page.

```powershell
$headers = @{ Authorization = "Bearer $env:FOLIO_API_KEY" }
$base = "http://127.0.0.1:8765/api/v1/documents"
$page = Invoke-RestMethod -Uri "${base}?limit=25" -Headers $headers
$page.documents
```

- `GET /api/v1/documents?limit=25` returns `documents` and `next`. Limits range from 1 to 100. When `next` is present, pass its value as `after` to continue in document ID order. This is a paginated view of current approvals. Refresh from the beginning to see edits.
- `GET /api/v1/documents/{id}` returns one object with `document_id`, `version` and the mapped `data`. Out-of-scope, unapproved, sample and unknown IDs return 404. Invalid or inactive keys return 401.

The bearer key applies only to `/api/v1`. Folio's workspace and integration management remain available to users and programs on this trusted PC without sign-in. Keep the server bound to loopback. Consult [storage and recovery](storage.md) before restoring backups.
