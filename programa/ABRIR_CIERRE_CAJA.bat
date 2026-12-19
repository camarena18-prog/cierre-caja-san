@echo off
cd /d "%~dp0"
call "%~dp0_python.bat"
%PY% CIERRE_CAJA.py
if %errorlevel% neq 0 (
    echo.
    echo [!] Error al iniciar el programa.
    echo     Si falta config.py ejecuta CONFIGURAR.bat
    pause
)
