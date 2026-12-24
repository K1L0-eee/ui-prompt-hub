@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting 采风 · VibeDeck at http://127.0.0.1:8766 ...
start "" "http://127.0.0.1:8766"
python server.py --host 127.0.0.1 --port 8766
