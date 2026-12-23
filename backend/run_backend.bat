@echo off
title HAWKVISION - Backend Server (FastAPI)
echo Starting HAWKVISION Backend on http://localhost:8000 ...
cd /d "%~dp0"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
pause

