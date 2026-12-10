@echo off
chcp 65001 >nul
setlocal

set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" (
    echo ERRO: Google Chrome nao encontrado.
    pause
    exit /b 1
)

curl.exe --fail --silent http://127.0.0.1:9223/json/version >nul 2>nul
if not errorlevel 1 (
    echo ERRO: A porta local 9223 ja esta em uso.
    pause
    exit /b 1
)

set "PROFILE=%LOCALAPPDATA%\SantanaAfiliadosBot\ChromeProfileVIP"
if not exist "%PROFILE%" mkdir "%PROFILE%"

echo Iniciando Chrome EXCLUSIVO do Chip VIP (porta 9223)...
start "Chrome - Santana WhatsApp VIP (Chip 2)" "%CHROME%" ^
    --remote-debugging-address=127.0.0.1 ^
    --remote-debugging-port=9223 ^
    --user-data-dir="%PROFILE%" ^
    --profile-directory=Default ^
    --disable-background-timer-throttling ^
    --disable-backgrounding-occluded-windows ^
    --disable-renderer-backgrounding ^
    https://web.whatsapp.com/

timeout /t 3 /nobreak >nul
echo.
echo Chrome VIP pronto na porta 9223!
echo Conecte o WhatsApp Web do seu 2o chip (exclusivo dos Grupos VIP).
echo Depois rode: iniciar_monitor_vip.bat
pause
