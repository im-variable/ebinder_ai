"""Streamlit UI for eBinder AI - supports 100+ documents with pagination."""

import streamlit as st
import requests

API_BASE = "http://localhost:8000"
PAGE_SIZE = 25

st.set_page_config(
    page_title="eBinder AI",
    page_icon="📁",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .status-approved { color: #059669; font-weight: 600; }
    .status-flagged { color: #d97706; font-weight: 600; }
    .status-rejected { color: #dc2626; font-weight: 600; }
    .status-pending { color: #64748b; font-weight: 600; }
    h1 { font-size: 1.8rem !important; }
</style>
""", unsafe_allow_html=True)


def api_ok():
    try:
        requests.get(f"{API_BASE}/documents", timeout=2)
        return True
    except requests.exceptions.RequestException:
        return False


st.sidebar.header("⚙️ Settings")
API_BASE = st.sidebar.text_input("API Base URL", value=API_BASE)
st.sidebar.divider()
st.sidebar.header("Navigation")
page = st.sidebar.radio(
    "Go to",
    ["📤 Upload", "📋 Documents", "📂 TMF View", "🔄 Redaction Jobs", "📥 Ingest Jobs"],
    label_visibility="collapsed",
)
if api_ok():
    st.sidebar.success("API connected")
else:
    st.sidebar.error("API not reachable")
st.sidebar.divider()
st.sidebar.caption("eBinder AI · Supports 100+ documents")

# --- Upload ---
if page == "📤 Upload":
    st.title("📤 Batch Upload")
    st.markdown("Upload up to **500+ PDFs** at once. Batches of 10+ files process in the background.")

    files = st.file_uploader(
        "Drag and drop PDFs here",
        type=["pdf"],
        accept_multiple_files=True,
    )

    if files:
        st.write(f"**{len(files)}** file(s) selected")
        if len(files) > 20:
            st.caption(f"Showing first 20 of {len(files)} files")
            for f in files[:20]:
                st.caption(f"• {f.name} ({f.size / 1024:.1f} KB)")
            st.caption("...")
        else:
            for f in files:
                st.caption(f"• {f.name} ({f.size / 1024:.1f} KB)")

        webhook_url = st.text_input("Webhook URL (optional, for batches 10+)", placeholder="https://...")
        if st.button("Ingest Documents", type="primary"):
            with st.status("Uploading and processing...", expanded=True) as status:
                try:
                    file_list = [("files", (f.name, f.read(), "application/pdf")) for f in files]
                    data = {"webhook_url": webhook_url} if webhook_url else {}
                    response = requests.post(
                        f"{API_BASE}/ingest",
                        files=file_list,
                        data=data,
                        timeout=120,
                    )
                    if response.ok:
                        r = response.json()
                        if "job_id" in r:
                            status.update(label=f"Job queued: {r['job_id'][:8]}... — check Ingest Jobs", state="complete")
                            st.success(f"**{r['total']}** files queued. Job ID: `{r['job_id']}`")
                            st.session_state["last_ingest_job"] = r["job_id"]
                        else:
                            status.update(label=f"Done — {r['ingested']} ingested", state="complete")
                            st.success(f"Ingested **{r['ingested']}** document(s)")
                        st.json(r)
                    else:
                        status.update(label="Error", state="error")
                        st.error(response.text)
                except Exception as e:
                    status.update(label="Error", state="error")
                    st.error(str(e))

# --- Documents (paginated) ---
elif page == "📋 Documents":
    st.title("📋 Documents")
    page_num = st.session_state.get("doc_page", 0)
    try:
        r = requests.get(f"{API_BASE}/documents", params={"limit": PAGE_SIZE, "offset": page_num * PAGE_SIZE}, timeout=5)
        if not r.ok:
            st.error("Failed to fetch documents")
        else:
            data = r.json()
            docs = data.get("items", [])
            total = data.get("total", 0)
            if not docs:
                st.info("No documents yet. Go to **Upload** to add PDFs.")
            else:
                st.caption(f"Showing {page_num * PAGE_SIZE + 1}–{min((page_num + 1) * PAGE_SIZE, total)} of {total}")
                # Multiselect for bulk actions
                doc_options = {f"{d.get('filename')} · {d.get('document_type')} ({d.get('id', '')[:8]})": d.get("id") for d in docs}
                selected_labels = st.multiselect(
                    "Select documents for bulk redaction",
                    options=list(doc_options.keys()),
                    default=[],
                    key="doc_multiselect",
                )
                selected_ids = [doc_options[l] for l in selected_labels]
                wh_bulk = st.text_input("Webhook (optional)", key="wh_bulk", placeholder="https://your-server.com/webhook")
                if st.button("Request Redaction for Selected", key="bulk_redact") and selected_ids:
                    for doc_id in selected_ids:
                        try:
                            rr = requests.post(f"{API_BASE}/documents/{doc_id}/redact", json={"webhook_url": wh_bulk or None}, timeout=10)
                            if rr.ok:
                                st.session_state[f"redact_job_{doc_id}"] = rr.json().get("job_id")
                        except Exception:
                            pass
                    st.success(f"Queued redaction for {len(selected_ids)} document(s).")
                    st.rerun()
                st.divider()
                for d in docs:
                    doc_id = d.get("id")
                    qc = d.get("qc_status", "pending")
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.markdown(f"**{d.get('filename', 'Unknown')}**")
                        st.caption(f"Type: {d.get('document_type')} · TMF: {d.get('tmf_path', '—')}")
                    with col2:
                        st.markdown(f'<span class="status-{qc}">{qc.upper()}</span>', unsafe_allow_html=True)
                    with st.expander("Redaction", expanded=False):
                        wh = st.text_input("Webhook (optional)", key=f"wh_{doc_id}", placeholder="https://...")
                        if st.button("Request Redacted PDF", key=f"req_{doc_id}"):
                            try:
                                rr = requests.post(
                                    f"{API_BASE}/documents/{doc_id}/redact",
                                    json={"webhook_url": wh or None},
                                    timeout=10,
                                )
                                if rr.ok:
                                    st.session_state[f"redact_job_{doc_id}"] = rr.json().get("job_id")
                                    st.success("Job queued.")
                                    st.rerun()
                            except Exception as ex:
                                st.error(str(ex))
                        jid = st.session_state.get(f"redact_job_{doc_id}")
                        if jid:
                            jr = requests.get(f"{API_BASE}/redaction/jobs/{jid}", timeout=5)
                            if jr.ok:
                                j = jr.json()
                                st.caption(f"Job: {j.get('status')}")
                                if j.get("status") == "completed":
                                    dl = requests.get(f"{API_BASE}/redaction/jobs/{jid}/download", timeout=30)
                                    if dl.ok:
                                        st.download_button("📥 Download", data=dl.content, file_name=f"{d.get('filename')}_redacted.pdf", mime="application/pdf", key=f"dl_{doc_id}")
                                elif j.get("status") == "failed":
                                    st.error(j.get("error"))
                    st.divider()
                # Pagination
                total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
                cols = st.columns([1, 2, 1])
                with cols[0]:
                    if st.button("◀ Prev", disabled=(page_num == 0), key="doc_prev"):
                        st.session_state["doc_page"] = max(0, page_num - 1)
                        st.rerun()
                with cols[1]:
                    st.write(f"Page {page_num + 1} / {max(1, total_pages)}")
                with cols[2]:
                    if st.button("Next ▶", disabled=(page_num >= total_pages - 1), key="doc_next"):
                        st.session_state["doc_page"] = min(total_pages - 1, page_num + 1)
                        st.rerun()
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API.")

# --- TMF View ---
elif page == "📂 TMF View":
    st.title("📂 Trial Master File")
    try:
        r = requests.get(f"{API_BASE}/tmf", timeout=5)
        if not r.ok:
            st.error("Failed to fetch TMF")
        else:
            tree = r.json()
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

# --- Redaction Jobs (paginated) ---
elif page == "🔄 Redaction Jobs":
    st.title("🔄 Redaction Jobs")
    rp = st.session_state.get("redact_page", 0)
    try:
        r = requests.get(f"{API_BASE}/redaction/jobs", params={"limit": PAGE_SIZE, "offset": rp * PAGE_SIZE}, timeout=5)
        if not r.ok:
            st.error("Failed to fetch jobs")
        else:
            data = r.json()
            jobs = data.get("items", [])
            total = data.get("total", 0)
            if not jobs:
                st.info("No redaction jobs yet.")
            else:
                st.caption(f"Showing {rp * PAGE_SIZE + 1}–{min((rp + 1) * PAGE_SIZE, total)} of {total}")
                for job in jobs:
                    jid = job.get("id", "")
                    doc_id = job.get("doc_id", "")
                    status = job.get("status", "unknown")
                    icon = "✅" if status == "completed" else "❌" if status == "failed" else "⏳"
                    with st.expander(f"{icon} {status} · {jid[:8]}...", expanded=(status != "completed")):
                        st.write(f"**Doc ID:** `{doc_id}`")
                        st.write(f"**Created:** {job.get('created_at')}")
                        if status == "completed":
                            dl = requests.get(f"{API_BASE}/redaction/jobs/{jid}/download", timeout=30)
                            if dl.ok:
                                st.download_button("📥 Download", data=dl.content, file_name=f"{doc_id}_redacted.pdf", mime="application/pdf", key=f"rj_{jid}")
                        elif status == "failed":
                            st.error(job.get("error"))
                total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
                c1, c2, c3 = st.columns([1, 2, 1])
                with c1:
                    if st.button("◀ Prev", disabled=(rp == 0), key="rj_prev"):
                        st.session_state["redact_page"] = max(0, rp - 1)
                        st.rerun()
                with c3:
                    if st.button("Next ▶", disabled=(rp >= total_pages - 1), key="rj_next"):
                        st.session_state["redact_page"] = min(total_pages - 1, rp + 1)
                        st.rerun()
                if st.button("🔄 Refresh"):
                    st.rerun()
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API.")

# --- Ingest Jobs ---
elif page == "📥 Ingest Jobs":
    st.title("📥 Ingest Jobs")
    ip = st.session_state.get("ingest_page", 0)
    try:
        r = requests.get(f"{API_BASE}/ingest/jobs", params={"limit": PAGE_SIZE, "offset": ip * PAGE_SIZE}, timeout=5)
        if not r.ok:
            st.error("Failed to fetch jobs")
        else:
            data = r.json()
            jobs = data.get("items", [])
            total = data.get("total", 0)
            if not jobs:
                st.info("No ingest jobs yet. Upload 10+ files to trigger background ingest.")
            else:
                st.caption(f"Showing {ip * PAGE_SIZE + 1}–{min((ip + 1) * PAGE_SIZE, total)} of {total}")
                for job in jobs:
                    jid = job.get("id", "")
                    status = job.get("status", "unknown")
                    total_f = job.get("total", 0)
                    proc = job.get("processed", 0)
                    fail = job.get("failed", 0)
                    icon = "✅" if status == "completed" else "❌" if status == "failed" else "⏳"
                    with st.expander(f"{icon} {status} · {proc}/{total_f} processed · {jid[:8]}...", expanded=(status != "completed")):
                        st.write(f"**Total:** {total_f} · **Processed:** {proc} · **Failed:** {fail}")
                        st.write(f"**Created:** {job.get('created_at')} · **Completed:** {job.get('completed_at') or '—'}")
                        if status == "failed":
                            st.error(job.get("error"))
                        elif status == "completed":
                            doc_ids = job.get("document_ids")
                            if isinstance(doc_ids, str):
                                import json
                                try:
                                    doc_ids = json.loads(doc_ids)
                                except Exception:
                                    doc_ids = []
                            if doc_ids:
                                st.caption(f"{len(doc_ids)} document(s) created")
                total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
                c1, c2, c3 = st.columns([1, 2, 1])
                with c1:
                    if st.button("◀ Prev", disabled=(ip == 0), key="ij_prev"):
                        st.session_state["ingest_page"] = max(0, ip - 1)
                        st.rerun()
                with c3:
                    if st.button("Next ▶", disabled=(ip >= total_pages - 1), key="ij_next"):
                        st.session_state["ingest_page"] = min(total_pages - 1, ip + 1)
                        st.rerun()
                if st.button("🔄 Refresh"):
                    st.rerun()
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to API.")
