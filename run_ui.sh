#!/bin/bash
# Run eBinder AI Streamlit UI (API must be running on port 8000)
cd "$(dirname "$0")"
streamlit run app_ui.py --server.port 8501
