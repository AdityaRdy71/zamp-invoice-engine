import requests
import pandas as pd
import streamlit as st

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="Zamp AP Decision Engine", layout="wide")
st.title("🧾 Zamp AP Invoice Decision Engine")
st.caption("Glass-box invoice processing: PDF/Scan → Extraction → Procurement Rules → Reasoned Decision")

tab1, tab2, tab3 = st.tabs(["📤 Process Invoice", "📋 Processed History", "📦 Live Purchase Orders"])

# --- TAB 1: Upload & Process ---
with tab1:
    uploaded_file = st.file_uploader(
        "Upload a vendor invoice (PDF, PNG, JPG)",
        type=["pdf", "png", "jpg", "jpeg"]
    )

    if uploaded_file is not None:
        if st.button("Run Decision Engine", type="primary"):
            with st.spinner("Extracting invoice and running procurement checks..."):
                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
                try:
                    response = requests.post(f"{API_URL}/invoices/process", files=files, timeout=60)
                    response.raise_for_status()
                    data = response.json()
                except Exception as e:
                    st.error(f"Could not reach API. Is FastAPI running? Error: {e}")
                    st.stop()

            # 1. Decision Banner
            decision = data["decision"]
            summary = data["summary"]

            if decision == "AUTO_APPROVE":
                st.success(f"✅ **{decision}** — {summary}")
            elif decision == "APPROVE_WITH_TOLERANCE_NOTE":
                st.warning(f"⚠️ **{decision}** — {summary}")
            elif decision == "HOLD_FOR_REVIEW":
                st.warning(f"⏸️ **{decision}** — {summary}")
            else:
                st.error(f"🛑 **{decision}** — {summary}")

            # 2. Two-column layout: Extracted Details (Left) + Audit Trace (Right)
            col1, col2 = st.columns(2)

            with col1:
                st.subheader("Extracted Invoice Data")
                inv = data["invoice"]
                st.write(f"**Vendor:** {inv.get('vendor_name') or 'Missing'}")
                st.write(f"**Invoice #:** {inv.get('invoice_number') or 'Missing'}")
                st.write(f"**Invoice Date:** {inv.get('invoice_date') or 'Missing'}")
                st.write(f"**PO Number (Invoice):** {inv.get('po_number') or 'None'}")
                st.write(f"**Matched PO (System):** {data.get('matched_po_number') or 'None'}")
                st.write(f"**Total:** {inv.get('currency', 'USD')} {inv.get('total')}")

                if inv.get("line_items"):
                    st.write("**Line Items:**")
                    st.dataframe(pd.DataFrame(inv["line_items"]), use_container_width=True)

            with col2:
                st.subheader("Step-by-Step Decision Trace")
                icons = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "INFO": "ℹ️"}
                for step in data["trace"]:
                    icon = icons.get(step["status"], "•")
                    st.markdown(f"{icon} **{step['step']}** (`{step['status']}`)")
                    st.caption(step["detail"])

# --- TAB 2: History & Export ---
with tab2:
    st.subheader("All Processed Invoices")
    try:
        history = requests.get(f"{API_URL}/invoices", timeout=10).json()
        if history:
            df = pd.DataFrame([
                {
                    "ID": h["id"],
                    "Invoice #": h["invoice_number"],
                    "Vendor": h["vendor_name"],
                    "PO #": h["po_number"],
                    "Total": h["total_amount"],
                    "Decision": h["decision"],
                    "Summary": h["summary"],
                }
                for h in history
            ])
            st.dataframe(df, use_container_width=True)

            csv = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="⬇️ Export Processed Invoices (CSV)",
                data=csv,
                file_name="zamp_processed_invoices.csv",
                mime="text/csv",
            )
        else:
            st.info("No invoices processed yet. Upload one in Tab 1!")
    except Exception:
        st.error("Could not load history. Make sure FastAPI is running on port 8000.")

# --- TAB 3: Live Purchase Orders ---
with tab3:
    st.subheader("Procurement System — Live PO Balances")
    try:
        pos = requests.get(f"{API_URL}/purchase-orders", timeout=10).json()
        st.dataframe(pd.DataFrame(pos), use_container_width=True)
    except Exception:
        st.error("Could not load Purchase Orders. Make sure FastAPI is running on port 8000.")