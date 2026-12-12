import os
from PIL import Image, ImageDraw, ImageFont

os.makedirs("sample_invoices", exist_ok=True)


def write_text_pdf(filepath: str, lines: list):
    """Generates a clean, machine-readable PDF (extractable by pypdf)."""
    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_lines = ["BT", "/F1 12 Tf", "50 750 Td", "18 TL"]
    for i, line in enumerate(lines):
        if i == 0:
            stream_lines.append(f"({esc(line)}) Tj")
        else:
            stream_lines.append(f"T* ({esc(line)}) Tj")
    stream_lines.append("ET")
    stream_data = "\n".join(stream_lines).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream_data)} >> stream\n".encode("latin-1")
        + stream_data
        + b"\nendstream endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    with open(filepath, "wb") as f:
        f.write(pdf)


def write_scanned_pdf(filepath: str, lines: list):
    """Generates an image-only scanned PDF (0 text chars -> forces Gemini Vision/OCR)."""
    img = Image.new("RGB", (1200, 1500), color=(250, 248, 242))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    except Exception:
        font = ImageFont.load_default()

    y = 90
    for line in lines:
        draw.text((80, y), line, fill=(30, 30, 30), font=font)
        y += 48

    img.save(filepath, "PDF", resolution=150.0)


# 1. Happy Path -> AUTO_APPROVE (updates PO-1001 from $0 to $4,000 / $10,000)
write_text_pdf("sample_invoices/01_happy_path_acme.pdf", [
    "INVOICE",
    "Vendor: Acme Cloud Services",
    "Invoice Number: INV-2026-1001",
    "Invoice Date: 2026-12-01",
    "Purchase Order: PO-1001",
    "------------------------------------------------------------",
    "Line Items:",
    "1. Cloud Compute Cluster (Qty: 1, Unit Price: $3000.00) - Amount: $3000.00",
    "2. Managed Database Storage (Qty: 1, Unit Price: $1000.00) - Amount: $1000.00",
    "------------------------------------------------------------",
    "Subtotal: $4000.00",
    "Tax: $0.00",
    "Total Due: $4000.00",
])

# 2. Edge Case 1: Cumulative Split-PO Overbill -> HOLD_FOR_REVIEW
# PO-1002 already has $6,000 billed out of $10,000. $4,500 looks fine alone, but $10,500 exceeds 2% limit.
write_text_pdf("sample_invoices/02_split_po_overbill_logistics.pdf", [
    "INVOICE",
    "Vendor: Global Logistics Ltd",
    "Invoice Number: INV-2026-2002",
    "Invoice Date: 2026-12-03",
    "Purchase Order: PO-1002",
    "------------------------------------------------------------",
    "Line Items:",
    "1. Freight Shipment Batch B (Qty: 1, Unit Price: $4000.00) - Amount: $4000.00",
    "2. Customs Clearance Handling (Qty: 1, Unit Price: $500.00) - Amount: $500.00",
    "------------------------------------------------------------",
    "Subtotal: $4500.00",
    "Tax: $0.00",
    "Total Due: $4500.00",
])

# 3. Edge Case 3: Implied PO Match -> HOLD_FOR_REVIEW (matches PO-1003 without PO printed)
write_text_pdf("sample_invoices/03_implied_po_apex.pdf", [
    "INVOICE",
    "Vendor: Apex Office Supplies",
    "Invoice Number: INV-2026-3001",
    "Invoice Date: 2026-12-05",
    "------------------------------------------------------------",
    "Line Items:",
    "1. Ergonomic Desk Chairs (Qty: 10, Unit Price: $200.00) - Amount: $2000.00",
    "2. Standing Desk Converters (Qty: 5, Unit Price: $100.00) - Amount: $500.00",
    "------------------------------------------------------------",
    "Subtotal: $2500.00",
    "Tax: $0.00",
    "Total Due: $2500.00",
])

# 4. Edge Case 2: 2% Variance Tolerance -> APPROVE_WITH_TOLERANCE_NOTE
# PO-1003 is $5,000. $5,075 is +$75 (1.5%), within the 2% ($100) policy limit.
write_text_pdf("sample_invoices/04_tolerance_within_2pct_apex.pdf", [
    "INVOICE",
    "Vendor: Apex Office Supplies",
    "Invoice Number: INV-2026-3002",
    "Invoice Date: 2026-12-06",
    "Purchase Order: PO-1003",
    "------------------------------------------------------------",
    "Line Items:",
    "1. Office Furniture Package (Qty: 1, Unit Price: $4900.00) - Amount: $4900.00",
    "2. Expedited Freight Surcharge (Qty: 1, Unit Price: $175.00) - Amount: $175.00",
    "------------------------------------------------------------",
    "Subtotal: $5075.00",
    "Tax: $0.00",
    "Total Due: $5075.00",
])

# 5. Edge Case 4: Near-Duplicate Detection -> HOLD_FOR_REVIEW
# Different invoice number, but same vendor & exact $4,000 total as INV-2026-1001.
write_text_pdf("sample_invoices/05_soft_duplicate_acme.pdf", [
    "INVOICE",
    "Vendor: Acme Cloud Services",
    "Invoice Number: INV-2026-1001-REV",
    "Invoice Date: 2026-12-07",
    "Purchase Order: PO-1001",
    "------------------------------------------------------------",
    "Line Items:",
    "1. Cloud Compute Cluster (Qty: 1, Unit Price: $3000.00) - Amount: $3000.00",
    "2. Managed Database Storage (Qty: 1, Unit Price: $1000.00) - Amount: $1000.00",
    "------------------------------------------------------------",
    "Subtotal: $4000.00",
    "Tax: $0.00",
    "Total Due: $4000.00",
])

# 6. Scanned Image PDF + Deterministic Math Error -> Vision/OCR Fallback + HOLD_FOR_REVIEW
# Line items ($1,200 + $800) + Tax ($100) = $2,100, but invoice claims $2,450.
write_scanned_pdf("sample_invoices/06_scanned_math_error.pdf", [
    "SCANNED VENDOR INVOICE",
    "Vendor: Acme Cloud Services",
    "Invoice Number: INV-2026-9999",
    "Invoice Date: 2026-12-08",
    "Purchase Order: PO-1001",
    "--------------------------------------------------",
    "1. Server Migration (Qty 1 x $1200.00) = $1200.00",
    "2. Security Audit   (Qty 1 x $800.00)  = $800.00",
    "--------------------------------------------------",
    "Subtotal: $2000.00",
    "Tax: $100.00",
    "TOTAL AMOUNT DUE: $2450.00",
])

print("Generated 6 sample PDFs in sample_invoices/")
