"""English and Spanish review labels. Keep the original text in document_versions."""
from datetime import date
from decimal import Decimal
import re
import unicodedata


def label(text):
    plain = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def is_invoice(category):
    return label(category) in {
        "invoice", "tax invoice", "sales invoice", "commercial invoice", "purchase invoice",
        "vendor invoice", "factura", "factura comercial", "factura electronica",
        "factura fiscal", "factura de venta", "factura de compra", "invoice factura", "factura invoice",
    }


NAMES = {
    "vendor": ("vendor", "vendor name", "supplier", "supplier name", "seller", "proveedor",
               "nombre del proveedor", "emisor", "vendedor", "razon social", "empresa"),
    "invoice_number": ("invoice number", "invoice no", "invoice id", "invoice num", "invoice",
                       "numero de factura", "numero factura", "n de factura", "n factura",
                       "no factura", "no de factura", "num factura", "factura no", "factura"),
    "issue_date": ("issue date", "date issued", "invoice date", "fecha de emision", "fecha emision",
                   "fecha de factura", "fecha factura", "fecha", "date"),
    "due_date": ("due date", "payment due date", "fecha de vencimiento", "fecha vencimiento", "vencimiento"),
    "bill_to": ("bill to", "billed to", "customer", "client", "cliente", "comprador", "facturar a", "receptor"),
    "currency": ("currency", "currency code", "moneda", "divisa"),
    "subtotal": ("subtotal", "sub total", "net amount", "base imponible"),
    "total": ("grand total", "invoice total", "total amount", "total factura", "total de factura",
              "importe total", "monto total", "total", "total due", "amount due", "total a pagar"),
}
TAX = re.compile(r"^(tax(?:es)?|sales tax|vat|iva|itbis|impuestos?|igv|gst|isv|isc|ieps|"
                 r"total tax(?:es)?|tax total|total impuestos|total de impuestos|total iva)"
                 r"(?: (?:rate|amount|[0-9 ]+))?$")
SUMMARIES = {"total tax", "total taxes", "tax total", "total impuestos", "total de impuestos"}
MONEY = r"(?:[A-Za-z]{1,3}\$|[$€£¥]|(?i:usd|eur|gbp|bob|bs\.?|dop|mxn|cop|ars|clp|pen|cad|gtq|s/))"


def number(raw):
    """Reject ambiguous single thousands separators instead of guessing a factor of 1000."""
    s = raw.strip().replace("−", "-")
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1].strip()
    s = re.sub(rf"^{MONEY}\s*|\s*{MONEY}$", "", s).strip()
    if s[:1] in ("-", "+"):
        if negative:
            return None
        negative = s[0] == "-"
        s = re.sub(rf"^{MONEY}\s*", "", s[1:].strip())
    if re.fullmatch(r"\d{1,3}(?:\s\d{3})+(?:[,.]\d+)?", s):
        s = re.sub(r"\s", "", s)
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)*", s):
        return None
    if "," in s and "." in s:
        group, decimal = (",", ".") if s.rfind(".") > s.rfind(",") else (".", ",")
        main, fraction = s.rsplit(decimal, 1)
        if not re.fullmatch(r"\d{1,3}(?:" + re.escape(group) + r"\d{3})+", main):
            return None
        s = main.replace(group, "") + "." + fraction
    elif "," in s or "." in s:
        parts = re.split("[,.]", s)
        if len(parts) > 2:
            if len(parts[0]) > 3 or any(len(p) != 3 for p in parts[1:]):
                return None
            s = "".join(parts)
        elif len(parts[1]) == 3 and len(parts[0]) <= 3 and int(parts[0]):
            return None
        else:
            s = ".".join(parts)
    return Decimal(("-" if negative else "") + s)


MONTHS = {name: n for n, names in enumerate((
    "jan january ene enero", "feb february febrero", "mar march marzo", "apr april abr abril",
    "may mayo", "jun june junio", "jul july julio", "aug august ago agosto",
    "sep sept september septiembre setiembre", "oct october octubre", "nov november noviembre",
    "dec december dic diciembre"), 1) for name in names.split()}


def parse_date(raw, language):
    parts = [s for s in label(raw).split() if s != "de"]
    if len(parts) != 3:
        return None
    a, b, c = parts
    try:
        if len(a) == 4 and a.isdigit():
            return date(int(a), int(b), int(c))
        if len(c) != 4:
            return None
        if a in MONTHS:
            return date(int(c), MONTHS[a], int(b))
        if b in MONTHS:
            return date(int(c), MONTHS[b], int(a))
        x, y = int(a), int(b)
        if x <= 12 and y <= 12 and x != y and language == "spa+eng":
            return None
        month, day = (y, x) if x > 12 or (language == "spa" and y <= 12) else (x, y)
        return date(int(c), month, day)
    except (ValueError, OverflowError):
        return None


UNITS = re.compile(
    r"(?i)(?:kg|g|mg|lb|lbs|oz|l|ml|lt|lts|litros?|liters?|m|cm|mm|m²|m³|"
    r"unidades?|und|uds?|pcs?|pzas?|units?|ea|cajas?|boxes|packs?|hrs?|horas?)\.?$"
)


def quantity(raw, position, warnings):
    text = raw.strip()
    suffix = UNITS.search(text)
    unit = None
    if suffix and suffix.start() and text[:suffix.start()].strip()[-1].isdigit():
        unit = suffix[0]
        text = text[:suffix.start()].strip()
    return typed(text, number, f"item {position} quantity", warnings), unit


def typed(raw, parser, name, warnings):
    value = parser(raw) if raw else None
    if raw and value is None:
        warnings.append(f"Check {name}. The original text was saved without a typed value.")
    return value


def headers(doc, warnings):
    fields = {}
    taxes = []
    for n, pair in enumerate(doc["fields"], 1):
        title, raw = pair["label"], pair["value"].strip()
        key = label(title)
        if not raw:
            continue
        fields.setdefault(key, raw)
        if not TAX.fullmatch(key):
            continue
        rate = re.search(r"(\d+(?:[.,]\d+)?)\s*%", title)
        percent = raw.endswith("%") or key.endswith(" rate")
        if percent:
            pct = typed(raw.rstrip("%"), number, title, warnings)
            amount = None
        else:
            pct = number(rate[1]) if rate else None
            amount = typed(raw, number, title, warnings)
        taxes.append((n, title, pct, amount, key in SUMMARIES))

    values = {name: next((fields[k] for k in aliases if k in fields), None)
              for name, aliases in NAMES.items()}
    for key in ("issue_date", "due_date"):
        values[key] = typed(values[key], lambda x: parse_date(x, doc["language"]),
                            key.replace("_", " "), warnings)
    for key in ("subtotal", "total"):
        values[key] = typed(values[key], number, key, warnings)
    for key in ("vendor", "invoice_number", "total"):
        if values[key] is None and not any(w.startswith("Check "+key+".") for w in warnings):
            warnings.append("Missing " + key.replace("_", " ") + ".")
    totals = [t[3] for t in taxes if t[4] and t[3] is not None]
    amounts = [t[3] for t in taxes if not t[4] and t[3] is not None]
    # A generic Tax alongside IVA/VAT can be a duplicate aggregate.
    generic = any(label(t[1]) in ("tax", "taxes", "impuestos") for t in taxes)
    if totals:
        tax_total = totals[0]
    elif len(amounts) > 1 and generic:
        warnings.append("Check overlapping tax fields. No tax total was calculated.")
        tax_total = None
    else:
        tax_total = sum(amounts) if amounts else None
    return values, taxes, tax_total
