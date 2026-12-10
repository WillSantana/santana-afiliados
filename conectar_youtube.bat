@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
echo ===================================================
echo  Conectando YouTube Shorts (API oficial OAuth 2.0)
echo ===================================================
.\venv\Scripts\python.exe manage.py setup_youtube
pause
