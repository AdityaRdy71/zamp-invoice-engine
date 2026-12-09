import json
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import init_db, SessionLocal, InvoiceRecord, PurchaseOrder
from app.extractor import extract_invoice_from_bytes
from app.engine import evaluate_invoice
from app.schemas import DecisionResult, TraceStep

# 1. Start the FastAPI app and make sure the database tables exist
app = FastAPI(title="Zamp AP Invoice Decision Engine")
init_db()


# 2. Helper that opens a database session for each request and closes it after
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# 3. Main Endpoint: Upload a PDF/image -> Extract -> Evaluate -> Return Decision + Trace
@app.post("/invoices/process", response_model=DecisionResult)
async def process_invoice(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    allowed_types = (".pdf", ".png", ".jpg", ".jpeg")
    if not file.filename.lower().endswith(allowed_types):
        raise HTTPException(
            status_code=400,
            detail="Only PDF, PNG, JPG, and JPEG files are supported."
        )

    file_bytes = await file.read()
    invoice, method_used = extract_invoice_from_bytes(file_bytes, file.filename)

    result = evaluate_invoice(invoice, db)

    # Add Step 0 (how the file was read) to the very front of the audit trace
    result.trace.insert(
        0,
        TraceStep(step="Document Ingestion", status="INFO", detail=method_used)
    )
    return result


# 4. View all processed invoices (for our Streamlit dashboard)
@app.get("/invoices")
def list_invoices(db: Session = Depends(get_db)):
    records = db.query(InvoiceRecord).order_by(InvoiceRecord.id.desc()).all()
    return [
        {
            "id": r.id,
            "invoice_number": r.invoice_number,
            "vendor_name": r.vendor_name,
            "po_number": r.po_number,
            "total_amount": r.total_amount,
            "decision": r.decision,
            "summary": r.summary,
            "trace": json.loads(r.trace_json),
        }
        for r in records
    ]


# 5. View all Purchase Orders & their live billed balances
@app.get("/purchase-orders")
def list_purchase_orders(db: Session = Depends(get_db)):
    pos = db.query(PurchaseOrder).all()
    return [
        {
            "po_number": p.po_number,
            "vendor_name": p.vendor_name,
            "total_amount": p.total_amount,
            "billed_amount": p.billed_amount,
            "remaining": round(p.total_amount - p.billed_amount, 2),
            "status": p.status,
        }
        for p in pos
    ]