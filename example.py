"""Synthetic invoice for an optional, reproducible end-to-end demo."""
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

FILENAME = "Meridian_Invoice_1048.pdf"
INVOICE_NUMBER = "INV-2026-1048"
LINES = (
    ("Brand identity design", "1", "$2,400.00", "$2,400.00"),
    ("Website development", "32", "$125.00", "$4,000.00"),
    ("Design consultation", "4", "$150.00", "$600.00"),
)
TAX = "$350.00"
TOTAL = "$7,350.00"


def invoice():
    page = Image.new("RGB", (1700, 2200), "white")
    draw = ImageDraw.Draw(page)
    navy, blue, muted = "#152845", "#235bec", "#54657c"

    def write(x, y, s, size=33, bold=False, color=navy, right=False):
        font = ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)
        draw.text((x, y), s, fill=color, font=font, anchor="rt" if right else "lt")

    def line(y):
        draw.line((120, y, 1580, y), fill="#d8e0ea", width=3)

    draw.polygon([(115, 215), (177, 107), (207, 159), (175, 215)], fill=blue)
    draw.polygon([(191, 215), (219, 167), (247, 215)], fill="#78a6ff")
    write(270, 139, "Meridian", 76, True)
    write(1580, 134, "INVOICE", 74, True, navy, True)
    write(120, 288, "Meridian Studio LLC", 38, True)
    write(120, 353, "482 Pine Street, Suite 200", 35, False, muted)
    write(120, 411, "Portland, OR 97204", 35, False, muted)
    for i, (label, value) in enumerate([("Invoice number", INVOICE_NUMBER),
                                       ("Issue date", "Dec 01, 2026"),
                                       ("Due date", "Dec 31, 2026")]):
        write(940, 288 + 66*i, label, 35, False, muted)
        write(1580, 288 + 66*i, value, 36, True, navy, True)
    line(528)
    write(120, 608, "BILL TO", 30, True, blue)
    write(120, 674, "Acme Industries", 42, True)
    write(120, 752, "210 Market Street", 35, False, muted)
    write(120, 810, "San Francisco, CA 94105", 35, False, muted)
    draw.rounded_rectangle((120, 958, 1580, 1068), radius=10, fill="#eff4fc")
    for i, row in enumerate([("Description", "Qty", "Rate", "Amount"), *LINES]):
        for j, value in enumerate(row):
            write([158, 894, 1200, 1542][j], 998 + i*130, value, 35, not i, navy, j>0)
        if i:
            line(1068+i*130)
    for i, (label, value) in enumerate([("Subtotal", "$7,000.00"), ("Tax (5%)", TAX),
                                        ("Total due (USD)", TOTAL)]):
        for x, s in [(870, label), (1542, value)]:
            write(x, 1540 + 100*i, s, 44 if i==2 else 35, i==2, blue if i==2 else navy, x==1542)
    line(1890)
    write(120, 1970, "Thank you for your business.", 36, True)
    write(120, 2040, "Payment terms: Net 30", 32, False, muted)
    buf = BytesIO()
    page.save(buf, "PDF", resolution=200, quality=96)
    return buf.getvalue()
