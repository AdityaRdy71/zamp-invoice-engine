import json
from sqlalchemy.orm import Session
from app.schemas import ExtractedInvoice, DecisionStatus, TraceStep, DecisionResult
from app.database import Vendor, PurchaseOrder, InvoiceRecord

# Policy setting: allow up to 2% variance (e.g., minor shipping/rounding)
TOLERANCE_PERCENT = 0.02


def evaluate_invoice(invoice: ExtractedInvoice, db: Session) -> DecisionResult:
    trace = []

    # --- STEP 1: Basic Required Fields Check ---
    missing_fields = []
    if not invoice.vendor_name:
        missing_fields.append("vendor_name")
    if not invoice.invoice_number:
        missing_fields.append("invoice_number")
    if invoice.total is None:
        missing_fields.append("total")

    if missing_fields:
        trace.append(TraceStep(
            step="Required Fields Check",
            status="FAIL",
            detail=f"Missing critical fields: {', '.join(missing_fields)}"
        ))
        return _save_and_return(
            invoice, DecisionStatus.HOLD_FOR_REVIEW, None,
            "Held: Missing required invoice fields.", trace, db
        )

    trace.append(TraceStep(
        step="Required Fields Check",
        status="PASS",
        detail="Vendor, invoice number, and total are all present."
    ))

    # --- STEP 2: Approved Vendor Check ---
    vendor = db.query(Vendor).filter(Vendor.name == invoice.vendor_name).first()
    if not vendor or not vendor.is_approved:
        trace.append(TraceStep(
            step="Vendor Check",
            status="FAIL",
            detail=f"Vendor '{invoice.vendor_name}' is not on the approved vendor list."
        ))
        return _save_and_return(
            invoice, DecisionStatus.HOLD_FOR_REVIEW, None,
            "Held: Unapproved vendor.", trace, db
        )

    trace.append(TraceStep(
        step="Vendor Check",
        status="PASS",
        detail=f"Vendor '{vendor.name}' is approved."
    ))

    # --- STEP 3: Exact & Soft Duplicate Check (Edge Case 4) ---
    exact_dup = db.query(InvoiceRecord).filter(
        InvoiceRecord.vendor_name == invoice.vendor_name,
        InvoiceRecord.invoice_number == invoice.invoice_number
    ).first()

    if exact_dup:
        trace.append(TraceStep(
            step="Duplicate Check",
            status="FAIL",
            detail=f"Exact duplicate found: Invoice '{invoice.invoice_number}' already processed."
        ))
        return _save_and_return(
            invoice, DecisionStatus.REJECT, invoice.po_number,
            "Rejected: Exact duplicate invoice.", trace, db
        )

    soft_dup = db.query(InvoiceRecord).filter(
        InvoiceRecord.vendor_name == invoice.vendor_name,
        InvoiceRecord.total_amount == invoice.total
    ).first()

    if soft_dup:
        trace.append(TraceStep(
            step="Duplicate Check",
            status="WARN",
            detail=f"Possible near-duplicate: Same vendor and exact total (${invoice.total}) as previous invoice '{soft_dup.invoice_number}'."
        ))
        return _save_and_return(
            invoice, DecisionStatus.HOLD_FOR_REVIEW, invoice.po_number,
            "Held: Possible near-duplicate invoice detected.", trace, db
        )

    trace.append(TraceStep(
        step="Duplicate Check",
        status="PASS",
        detail="No exact or near-duplicate invoices found."
    ))

    # --- STEP 4: Deterministic Math Check ---
    if invoice.line_items:
        calculated_subtotal = round(sum(item.amount for item in invoice.line_items), 2)
        expected_total = round(calculated_subtotal + (invoice.tax or 0.0), 2)
        if abs(expected_total - invoice.total) > 0.01:
            trace.append(TraceStep(
                step="Math Verification",
                status="FAIL",
                detail=f"Line items (${calculated_subtotal}) + tax (${invoice.tax or 0.0}) = ${expected_total}, but invoice total says ${invoice.total}."
            ))
            return _save_and_return(
                invoice, DecisionStatus.HOLD_FOR_REVIEW, invoice.po_number,
                "Held: Invoice math does not add up.", trace, db
            )

    trace.append(TraceStep(
        step="Math Verification",
        status="PASS",
        detail="Invoice line items, tax, and total math verified."
    ))

    # --- STEP 5: PO Matching — Explicit vs. Implied (Edge Case 3) ---
    po = None
    is_implied_po = False

    if invoice.po_number:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == invoice.po_number).first()
        if not po:
            trace.append(TraceStep(
                step="PO Matching",
                status="FAIL",
                detail=f"Referenced PO '{invoice.po_number}' does not exist in procurement system."
            ))
            return _save_and_return(
                invoice, DecisionStatus.HOLD_FOR_REVIEW, None,
                "Held: PO number not found.", trace, db
            )
        trace.append(TraceStep(
            step="PO Matching",
            status="PASS",
            detail=f"Matched explicit PO '{po.po_number}' (Total: ${po.total_amount}, Already Billed: ${po.billed_amount})."
        ))
    else:
        # No PO number on invoice -> search for an open PO from this vendor
        candidate_pos = db.query(PurchaseOrder).filter(
            PurchaseOrder.vendor_name == invoice.vendor_name,
            PurchaseOrder.status == "OPEN"
        ).all()

        if len(candidate_pos) == 1:
            po = candidate_pos[0]
            is_implied_po = True
            trace.append(TraceStep(
                step="PO Matching",
                status="WARN",
                detail=f"No PO number on invoice. Found 1 open PO for this vendor: '{po.po_number}' (Implied Match)."
            ))
        else:
            trace.append(TraceStep(
                step="PO Matching",
                status="FAIL",
                detail="No PO number on invoice and could not uniquely identify an open PO."
            ))
            return _save_and_return(
                invoice, DecisionStatus.HOLD_FOR_REVIEW, None,
                "Held: Missing PO number with no clear match.", trace, db
            )

    # --- STEP 6: Cumulative Split-PO & Tolerance Check (Edge Cases 1 & 2) ---
    new_cumulative_total = round(po.billed_amount + invoice.total, 2)
    variance = round(new_cumulative_total - po.total_amount, 2)
    tolerance_limit = round(po.total_amount * TOLERANCE_PERCENT, 2)

    if variance > tolerance_limit:
        trace.append(TraceStep(
            step="PO Balance & Tolerance Check",
            status="FAIL",
            detail=f"Over-billed! Previous billed (${po.billed_amount}) + this invoice (${invoice.total}) = ${new_cumulative_total}, exceeding PO total (${po.total_amount}) by ${variance} (max allowed variance: ${tolerance_limit})."
        ))
        return _save_and_return(
            invoice, DecisionStatus.HOLD_FOR_REVIEW, po.po_number,
            f"Held: Cumulative billing exceeds PO by ${variance}.", trace, db
        )

    # If it was an Implied PO, always hold for human confirmation even if numbers fit
    if is_implied_po:
        return _save_and_return(
            invoice, DecisionStatus.HOLD_FOR_REVIEW, po.po_number,
            f"Held: Implied match to {po.po_number} needs 1-click human confirmation.", trace, db
        )

    # Within tolerance (0 < variance <= 2%) -> Approve with note
    if variance > 0:
        trace.append(TraceStep(
            step="PO Balance & Tolerance Check",
            status="WARN",
            detail=f"Exceeds PO by ${variance}, which is within the {int(TOLERANCE_PERCENT*100)}% policy tolerance (${tolerance_limit})."
        ))
        po.billed_amount = new_cumulative_total
        return _save_and_return(
            invoice, DecisionStatus.APPROVE_WITH_TOLERANCE_NOTE, po.po_number,
            f"Approved with tolerance note (+${variance} within 2% limit).", trace, db
        )

    # Exact or under PO balance -> Clean Auto-Approve!
    trace.append(TraceStep(
        step="PO Balance & Tolerance Check",
        status="PASS",
        detail=f"Cumulative billed (${new_cumulative_total}) is within PO total (${po.total_amount})."
    ))
    po.billed_amount = new_cumulative_total
    return _save_and_return(
        invoice, DecisionStatus.AUTO_APPROVE, po.po_number,
        "Auto-approved: All procurement and math checks passed.", trace, db
    )


def _save_and_return(
    invoice: ExtractedInvoice,
    decision: DecisionStatus,
    matched_po: str,
    summary: str,
    trace: list,
    db: Session
) -> DecisionResult:
    """Helper function: saves the result to SQLite and returns the clean DecisionResult."""
    record = InvoiceRecord(
        invoice_number=invoice.invoice_number or "UNKNOWN",
        vendor_name=invoice.vendor_name or "UNKNOWN",
        invoice_date=invoice.invoice_date,
        po_number=matched_po,
        total_amount=invoice.total,
        decision=decision.value,
        summary=summary,
        trace_json=json.dumps([t.model_dump() for t in trace])
    )
    db.add(record)
    db.commit()

    return DecisionResult(
        invoice=invoice,
        decision=decision,
        matched_po_number=matched_po,
        summary=summary,
        trace=trace
    )