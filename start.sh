#!/usr/bin/env bash
python -u worker.py &
uvicorn main:app --host 0.0.0.0 --port $PORT