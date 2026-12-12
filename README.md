# Zamp AP Invoice Decision Engine (Case Study PS-1)

An end-to-end, glass-box Accounts Payable invoice processing pipeline that ingests digital PDFs or scanned image invoices, extracts structured fields via Gemini, validates them through a **6-gate deterministic rule engine**, and produces an auditable payout decision with live Purchase Order tracking.

## Architecture

1. **Ingestion & Extraction (`app/extractor.py`)**
   - Attempts fast local text extraction (`pypdf`).
   - Automatically falls back to **Gemini Multimodal Vision/OCR** when extracted text is under 50 characters (scanned PDFs, PNGs, JPEGs).
   - Enforces strict Pydantic JSON output (`ExtractedInvoice`) with automatic retry and model fallback.
2. **Deterministic 6-Gate Decision Engine (`app/engine.py`)**
   - **Gate 1 — Required Fields:** Holds incomplete documents missing vendor, invoice number, or total.
   - **Gate 2 — Approved Vendor Check:** Validates against the procurement vendor table.
   - **Gate 3 — Exact & Near-Duplicate Detection:** Rejects exact duplicates (`vendor + invoice_number`) and holds near-duplicates (`vendor + exact total` under a new invoice number).
   - **Gate 4 — Deterministic Math Verification:** Independently verifies `sum(line_items) + tax == total` in Python instead of trusting LLM arithmetic.
   - **Gate 5 — Explicit & Implied PO Matching:** Matches explicit PO references or resolves missing POs against unique open vendor POs (holding implied matches for 1-click human confirmation).
   - **Gate 6 — Cumulative Split-PO & 2% Variance Policy:** Tracks running billed totals in SQLite (`app/database.py`), auto-approves within PO balance, approves with a tolerance note for variances within 2%, and holds cumulative overbilling above 2%.
3. **Interactive UI & API (`app/ui.py`, `app/main.py`)**
   - Live stage-by-stage execution view, full audit trace per run, processed history with CSV export, and real-time PO balances.

## Built-in Sample Scenarios (`sample_invoices/`)

| File                                 | Scenario Tested                                                                    | Expected Decision             |
| :----------------------------------- | :--------------------------------------------------------------------------------- | :---------------------------- |
| `01_happy_path_acme.pdf`             | Clean digital PDF within open PO balance                                           | `AUTO_APPROVE`                |
| `02_split_po_overbill_logistics.pdf` | Cumulative split-PO billing exceeding limit (`$6,000 + $4,500 > $10,000`)          | `HOLD_FOR_REVIEW`             |
| `03_implied_po_apex.pdf`             | Missing PO number resolved to unique open vendor PO (`PO-1003`)                    | `HOLD_FOR_REVIEW`             |
| `04_tolerance_within_2pct_apex.pdf`  | Minor freight variance (`+$75` / `1.5%`, within 2% policy limit)                   | `APPROVE_WITH_TOLERANCE_NOTE` |
| `05_soft_duplicate_acme.pdf`         | Near-duplicate (revised invoice # with identical vendor & `$4,000` total)          | `HOLD_FOR_REVIEW`             |
| `06_scanned_math_error.pdf`          | Image-only scan (Vision/OCR fallback) + arithmetic mismatch (`$2,100` vs `$2,450`) | `HOLD_FOR_REVIEW`             |

## Run Locally

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="your-key-here"
streamlit run app/ui.py
```
