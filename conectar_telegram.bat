@echo off
chcp 65001 >nul
echo ======================================================
echo  Santana Afiliados Bot - Conectar Conta do Telegram
echo ======================================================
cd /d "%~dp0backend"
.\venv\Scripts\python.exe manage.py setup_telegram
echo.
pause
