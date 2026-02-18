"""Streamlit UI for eBinder AI - drag-and-drop upload, documents, TMF, and redaction jobs."""

import streamlit as st
import requests
import time

API_BASE = "http://localhost:8000"

st.set_page_config(
    page_title="eBinder AI",
    page_icon="📁",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for a cleaner look
st.markdown("""
<style>
    .stMetric { background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%); padding: 1rem; border-radius: 8px; }
    .doc-card { padding: 1rem; border-radius: 8px; border: 1px solid #e2e8f0; margin-bottom: 0.5rem; }
    .status-approved { color: #059669; font-weight: 600; }
    .status-flagged { color: #d97706; font-weight: 600; }
    .status-rejected { color: #dc2626; font-weight: 600; }
    .status-pending { color: #64748b; font-weight: 600; }
    h1 { font-size: 1.8rem !important; }
</style>
""", unsafe_allow_html=True)


def api_ok():
    """Check if API is reachable."""
    try:
        r = requests.get(f"{API_BASE}/documents", timeout=2)
        return True
    except requests.exceptions.RequestException:
        return False


# Sidebar
st.sidebar.header("⚙️ Settings")
API_BASE = st.sidebar.text_input("API Base URL", value=API_BASE, help="eBinder API URL")

st.sidebar.divider()
st.sidebar.header("Navigation")
page = st.sidebar.radio(
    "Go to",
    ["📤 Upload", "📋 Documents", "📂 TMF View", "🔄 Redaction Jobs"],
    label_visibility="collapsed",
)

# API status
if api_ok():
    st.sidebar.success("API connected")
else:
    st.sidebar.error("API not reachable")
    st.sidebar.caption("Start: `uvicorn ebinder.api:app --reload --port 8000`")

st.sidebar.divider()
st.sidebar.caption("eBinder AI · Active Digital Binder Agent")

# --- Upload Page ---
if page == "📤 Upload":
    st.title("📤 Batch Upload")
    st.markdown("Upload PDFs (CVs, Medical Licenses, FDA 1572 forms) for automatic ingestion, classification, and TMF filing.")

    files = st.file_uploader(
        "Drag and drop PDFs here",
        type=["pdf"],
        accept_multiple_files=True,
        help="Select one or more PDF files",
    )

    if files:
        st.write(f"**{len(files)}** file(s) selected")
        for f in files:
            st.caption(f"• {f.name} ({f.size / 1024:.1f} KB)")

        if st.button("Ingest Documents", type="primary"):
            with st.status("Processing documents...", expanded=True) as status:
                try:
                    file_list = [("files", (f.name, f.read(), "application/pdf")) for f in files]
                    response = requests.post(f"{API_BASE}/ingest", files=file_list, timeout=60)
                    if response.ok:
                        data = response.json()
                        status.update(label=f"Done — ingested {data['ingested']} document(s)", state="complete")
                        st.success(f"Ingested **{data['ingested']}** document(s)")
                        st.json(data)
                    else:
                        status.update(label="Error", state="error")
                        st.error(response.text)
                except requests.exceptions.ConnectionError:
                    status.update(label="Connection failed", state="error")
                    st.error("Cannot connect to API. Ensure the server is running.")
                except Exception as e:
                    status.update(label="Error", state="error")
                    st.error(str(e))

# --- Documents Page ---
elif page == "📋 Documents":
    st.title("📋 Documents")
    st.markdown("View documents, request redaction (runs in background), and download redacted PDFs when ready.")

    try:
        response = requests.get(f"{API_BASE}/documents", timeout=5)
        if not response.ok:
            st.error("Failed to fetch documents")
        else:
            docs = response.json()
            if not docs:
                st.info("No documents yet. Go to **Upload** to add PDFs.")
            else:
                for d in docs:
                    qc = d.get("qc_status", "pending")
                    status_class = f"status-{qc}"
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.markdown(f"**{d.get('filename', 'Unknown')}**")
                        st.caption(f"Type: {d.get('document_type', '—')} · TMF: {d.get('tmf_path', '—')} · {d.get('created_at', '')}")
                    with col2:
                        st.markdown(f'<span class="{status_class}">{qc.upper()}</span>', unsafe_allow_html=True)

                    doc_id = d.get("id")
                    with st.expander("Redaction", expanded=False):
                        webhook_url = st.text_input(
                            "Webhook URL (optional)",
                            key=f"webhook_{doc_id}",
                            placeholder="https://your-server.com/webhook",
                        )
                        col_a, col_b = st.columns(2)
                        with col_a:
                            if st.button("Request Redacted PDF", key=f"req_{doc_id}"):
                                try:
                                    r = requests.post(
                                        f"{API_BASE}/documents/{doc_id}/redact",
                                        json={"webhook_url": webhook_url or None},
                                        timeout=10,
                                    )
                                    if r.ok:
                                        data = r.json()
                                        st.session_state[f"redact_job_{doc_id}"] = data.get("job_id")
                                        st.success("Job queued. Check status below or in Redaction Jobs.")
                                        st.rerun()
                                    else:
                                        st.error(r.text)
                                except Exception as e:
                                    st.error(str(e))

                        job_id = st.session_state.get(f"redact_job_{doc_id}")
                        if job_id:
                            st.caption(f"Job: `{job_id}`")
                            status_r = requests.get(f"{API_BASE}/redaction/jobs/{job_id}", timeout=5)
                            if status_r.ok:
                                job = status_r.json()
                                st_status = job.get("status", "unknown")
                                if st_status == "completed":
                                    st.success("Redaction complete")
                                    dl_r = requests.get(f"{API_BASE}/redaction/jobs/{job_id}/download", timeout=30)
                                    if dl_r.ok:
                                        st.download_button(
                                            "📥 Download Redacted PDF",
                                            data=dl_r.content,
                                            file_name=f"{d.get('filename', 'doc')}_redacted.pdf",
                                            mime="application/pdf",
                                            key=f"dl_{doc_id}",
                                        )
                                elif st_status == "failed":
                                    st.error(job.get("error", "Redaction failed"))
                                else:
                                    st.info(f"Status: {st_status} — refresh to check again")
                    st.divider()
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API. Start the server first.")

# --- TMF View ---
elif page == "📂 TMF View":
    st.title("📂 Trial Master File")
    st.markdown("Documents organized by TMF taxonomy.")

    try:
        response = requests.get(f"{API_BASE}/tmf", timeout=5)
        if not response.ok:
            st.error("Failed to fetch TMF")
        else:
            tree = response.json()
            if not tree:
                st.info("TMF is empty.")
            else:
                for path in sorted(tree.keys()):
                    docs = tree[path]
                    with st.expander(f"📂 {path} ({len(docs)} doc(s))", expanded=True):
                        for d in docs:
                            qc = d.get("qc_status", "approved")
                            icon = "✅" if qc == "approved" else "⚠️" if qc == "flagged" else "❌"
                            st.write(f"{icon} **{d.get('filename')}** — {d.get('document_type')}")
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API.")

# --- Redaction Jobs Page ---
elif page == "🔄 Redaction Jobs":
    st.title("🔄 Redaction Jobs")
    st.markdown("Track all redaction jobs. Request redaction from the Documents page.")

    try:
        r = requests.get(f"{API_BASE}/redaction/jobs", timeout=5)
        if not r.ok:
            st.error("Failed to fetch jobs")
        else:
            jobs = r.json()
            if not jobs:
                st.info("No redaction jobs yet. Request redaction from the **Documents** page.")
            else:
                for job in jobs:
                    job_id = job.get("id", "")
                    doc_id = job.get("doc_id", "")
                    status = job.get("status", "unknown")
                    icon = "✅" if status == "completed" else "❌" if status == "failed" else "⏳"
                    with st.expander(f"{icon} Job `{job_id[:8]}...` · {status}", expanded=(status != "completed")):
                        st.write(f"**Doc ID:** `{doc_id}`")
                        st.write(f"**Created:** {job.get('created_at', '—')}")
                        st.write(f"**Completed:** {job.get('completed_at') or '—'}")
                        if status == "completed":
                            dl_r = requests.get(f"{API_BASE}/redaction/jobs/{job_id}/download", timeout=30)
                            if dl_r.ok:
                                st.download_button(
                                    "📥 Download Redacted PDF",
                                    data=dl_r.content,
                                    file_name=f"{doc_id}_redacted.pdf",
                                    mime="application/pdf",
                                    key=f"dl_job_{job_id}",
                                )
                        elif status == "failed" and job.get("error"):
                            st.error(job.get("error"))
                if st.button("🔄 Refresh"):
                    st.rerun()
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API.")
