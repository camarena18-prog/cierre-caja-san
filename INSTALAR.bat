@echo off
rem ==========================================================
rem   Instalador de Cierre de Caja (Japain SAN)
rem   Descarga instalar.ps1 de GitHub (o usa el de esta carpeta)
rem ==========================================================
setlocal
set "PS1=%~dp0instalar.ps1"
if exist "%PS1%" goto correr
set "PS1=%TEMP%\instalar_cierre_caja.ps1"
echo Descargando instalador de GitHub...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing 'https://raw.githubusercontent.com/camarena18-prog/cierre-caja-san/main/instalar.ps1' -OutFile '%PS1%'"
if not exist "%PS1%" (
    echo [!] No se pudo descargar el instalador. Revisa la conexion a internet.
    pause
    exit /b 1
)
:correr
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
echo.
pause
