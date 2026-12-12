import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Ensure repo root is on sys.path (required for Streamlit Community Cloud)
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Load GEMINI_API_KEY from Streamlit Secrets when deployed to the cloud
if not os.getenv("GEMINI_API_KEY"):
    try:
        if "GEMINI_API_KEY" in st.secrets:
            os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass

from app.database import Base, InvoiceRecord, PurchaseOrder, SessionLocal, engine, init_db
from app.engine import evaluate_invoice
from app.extractor import extract_invoice_from_bytes

# Initialize SQLite tables & seed vendors/POs on first run
init_db()

SAMPLE_DIR = ROOT_DIR / "sample_invoices"


def esc_md(text: str) -> str:
    """Prevent Streamlit from rendering dollar amounts as LaTeX math."""
    return str(text).replace("$", "\\$")


def reset_demo_database() -> None:
    """Wipe processed invoices and restore seeded vendors & purchase orders."""
    Base.metadata.drop_all(bind=engine)
    init_db()


def render_decision_banner(decision: str, summary: str) -> None:
    safe_summary = esc_md(summary)
    if decision == "AUTO_APPROVE":
        st.success(f"✅ **{decision}** — {safe_summary}")
    elif decision == "APPROVE_WITH_TOLERANCE_NOTE":
        st.warning(f"⚠️ **{decision}** — {safe_summary}")
    elif decision == "HOLD_FOR_REVIEW":
        st.warning(f"⏸️ **{decision}** — {safe_summary}")
    else:
        st.error(f"🛑 **{decision}** — {safe_summary}")


def render_trace(trace_steps: list) -> None:
    icons = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "INFO": "ℹ️"}
    for step in trace_steps:
        icon = icons.get(step["status"], "•")
        st.markdown(f"{icon} **{step['step']}** (`{step['status']}`)")
        st.caption(esc_md(step["detail"]))


st.set_page_config(page_title="Zamp AP Decision Engine", page_icon="🧾", layout="wide")

# --- SIDEBAR: Demo Controls & Policy Summary ---
with st.sidebar:
    st.header("Demo Controls")
    st.caption("Reset SQLite to re-run the happy path or edge cases from a clean slate.")
    if st.button("🔄 Reset Demo Database", width="stretch"):
        reset_demo_database()
        st.session_state.pop("last_result", None)
        st.success("Database reset to initial PO balances.")
        st.rerun()

    st.divider()
    st.subheader("Active Policy Rules")
    st.markdown(
        "- **Gate 1:** Required fields (vendor, invoice #, total)\n"
        "- **Gate 2:** Approved vendor list verification\n"
        "- **Gate 3:** Exact & near-duplicate detection\n"
        "- **Gate 4:** Deterministic Python math check\n"
        "- **Gate 5:** Explicit & implied PO matching\n"
        "- **Gate 6:** Cumulative split-PO & **2% tolerance**"
    )

st.title("🧾 Zamp AP Invoice Decision Engine")
st.caption("Glass-box invoice processing: PDF/Scan → Extraction → 6-Gate Deterministic Rules → Reasoned Decision")

tab1, tab2, tab3 = st.tabs(["📤 Process Invoice", "📋 Processed History", "📦 Live Purchase Orders"])

# --- TAB 1: Upload / Sample Loader & Live Run View ---
with tab1:
    sample_files = sorted(SAMPLE_DIR.glob("*.pdf")) if SAMPLE_DIR.exists() else []
    input_mode = st.radio(
        "Invoice Source",
        ["Upload PDF / Image", "Load Built-in Sample Invoice"],
        horizontal=True,
    )

    file_bytes = None
    file_name = None

    if input_mode == "Upload PDF / Image":
        uploaded_file = st.file_uploader(
            "Upload a vendor invoice (PDF, PNG, JPG)",
            type=["pdf", "png", "jpg", "jpeg"],
        )
        if uploaded_file is not None:
            file_bytes = uploaded_file.getvalue()
            file_name = uploaded_file.name
    else:
        if sample_files:
            selected_name = st.selectbox(
                "Pick a test scenario (happy path + edge cases)",
                [f.name for f in sample_files],
            )
            selected_path = SAMPLE_DIR / selected_name
            file_bytes = selected_path.read_bytes()
            file_name = selected_path.name
            st.download_button(
                label=f"⬇️ Download {file_name}",
                data=file_bytes,
                file_name=file_name,
                mime="application/pdf",
            )
        else:
            st.info("No sample PDFs found in `sample_invoices/`.")

    if file_bytes is not None and file_name is not None:
        if st.button("Run Decision Engine", type="primary"):
            with st.status(f"Processing `{file_name}`...", expanded=True) as status:
                try:
                    st.write("📄 **Stage 1/3 — Document Ingestion & Extraction:** Reading PDF text or falling back to Gemini Vision/OCR...")
                    invoice, method_used = extract_invoice_from_bytes(file_bytes, file_name)
                    st.write(f"✓ Extraction complete via `{method_used}`")

                    st.write("⚙️ **Stage 2/3 — Deterministic Validation:** Running 6-gate procurement, duplicate, math, and split-PO checks...")
                    db = SessionLocal()
                    try:
                        result = evaluate_invoice(invoice, db)
                    finally:
                        db.close()

                    data = result.model_dump(mode="json")
                    data["trace"] = [
                        {"step": "Document Ingestion", "status": "INFO", "detail": method_used}
                    ] + data["trace"]

                    st.write(f"⚖️ **Stage 3/3 — Decision Recorded:** `{data['decision']}`")
                    status.update(label=f"Completed — {data['decision']}", state="complete", expanded=False)
                    st.session_state["last_result"] = data
                except Exception as e:
                    status.update(label="Processing failed", state="error", expanded=True)
                    st.error(f"Pipeline error: {e}")
                    st.stop()

    if "last_result" in st.session_state:
        data = st.session_state["last_result"]
        render_decision_banner(data["decision"], data["summary"])

        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Extracted Invoice Data")
            inv = data["invoice"]
            st.write(f"**Vendor:** {inv.get('vendor_name') or 'Missing'}")
            st.write(f"**Invoice #:** {inv.get('invoice_number') or 'Missing'}")
            st.write(f"**Invoice Date:** {inv.get('invoice_date') or 'Missing'}")
            st.write(f"**PO Number (Invoice):** {inv.get('po_number') or 'None'}")
            st.write(f"**Matched PO (System):** {data.get('matched_po_number') or 'None'}")
            st.write(f"**Total:** {esc_md(inv.get('currency') or 'USD')} {inv.get('total')}")

            if inv.get("line_items"):
                st.write("**Line Items:**")
                st.dataframe(pd.DataFrame(inv["line_items"]), width="stretch")

        with col2:
            st.subheader("Step-by-Step Decision Trace")
            render_trace(data["trace"])

# --- TAB 2: History, Trace Inspector & Export ---
with tab2:
    st.subheader("All Processed Invoices")
    db = SessionLocal()
    try:
        records = db.query(InvoiceRecord).order_by(InvoiceRecord.id.desc()).all()
    finally:
        db.close()

    if records:
        df = pd.DataFrame([
            {
                "ID": r.id,
                "Invoice #": r.invoice_number,
                "Vendor": r.vendor_name,
                "PO #": r.po_number or "None",
                "Total": r.total_amount,
                "Decision": r.decision,
                "Summary": r.summary,
            }
            for r in records
        ])
        st.dataframe(df, width="stretch", hide_index=True)

        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="⬇️ Export Processed Invoices (CSV)",
            data=csv,
            file_name="zamp_processed_invoices.csv",
            mime="text/csv",
        )

        st.divider()
        st.subheader("Inspect Saved Audit Trace")
        selected_id = st.selectbox(
            "Select an invoice run to inspect",
            [r.id for r in records],
            format_func=lambda rid: next(
                f"#{r.id} — {r.invoice_number} ({r.vendor_name}) → {r.decision}"
                for r in records
                if r.id == rid
            ),
        )
        chosen = next(r for r in records if r.id == selected_id)
        render_trace(json.loads(chosen.trace_json))
    else:
        st.info("No invoices processed yet. Upload or pick a sample invoice in Tab 1.")

# --- TAB 3: Live Purchase Orders ---
with tab3:
    st.subheader("Procurement System — Live PO Balances")
    db = SessionLocal()
    try:
        pos = db.query(PurchaseOrder).all()
    finally:
        db.close()

    po_df = pd.DataFrame([
        {
            "PO Number": p.po_number,
            "Vendor": p.vendor_name,
            "PO Total ($)": p.total_amount,
            "Already Billed ($)": p.billed_amount,
            "Remaining ($)": round(p.total_amount - p.billed_amount, 2),
            "Status": p.status,
        }
        for p in pos
    ])
    st.dataframe(po_df, width="stretch", hide_index=True)