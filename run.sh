#!/bin/bash
# Run eBinder AI API
cd "$(dirname "$0")"
export PYTHONPATH="${PYTHONPATH}:$(pwd)/src"
uvicorn ebinder.api:app --reload --host 0.0.0.0 --port 8000
