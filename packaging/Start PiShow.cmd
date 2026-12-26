@echo off
setlocal
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
    echo Install and start Docker Desktop, then open this file again.
    echo https://www.docker.com/products/docker-desktop/
    pause
    exit /b 1
)
if not defined PISHOW_MEDIA_POLL_INTERVAL_SECONDS set "PISHOW_MEDIA_POLL_INTERVAL_SECONDS=5"
docker compose up -d --wait --wait-timeout 120
if errorlevel 1 (
    echo PiShow could not start. See the messages above.
    docker compose logs --tail 30
    pause
    exit /b 1
)
for /f "tokens=2 delims=:" %%P in ('docker compose port pishow 8000') do set "PISHOW_WEB_PORT=%%P"
start "" "http://localhost:%PISHOW_WEB_PORT%/admin"
powershell.exe -NoProfile -Command "Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object { $_.IPv4Address.IPAddress } | ForEach-Object { 'On your TV: http://{0}:%PISHOW_WEB_PORT%/' -f $_ }"
echo Keep this computer on while watching.
pause
