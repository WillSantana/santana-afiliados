@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
echo ============================================================
echo  Monitor VIP Exclusivo (Chip 2 - porta 9223 / vip-only)
echo ============================================================
.\venv\Scripts\python.exe manage.py monitor_whatsapp_offers --send --channel-mode vip-only --chrome-address 127.0.0.1:9223
pause
