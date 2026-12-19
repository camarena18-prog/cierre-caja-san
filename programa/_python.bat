@echo off
rem Busca el Python de 32 bits (Japain lo requiere). Deja el comando en %PY%.
set "PY="
set "PYEXE="
if exist "%~dp0python32.txt" set /p PYEXE=<"%~dp0python32.txt"
if defined PYEXE if exist "%PYEXE%" set PY="%PYEXE%"
if not defined PY (
    py -3-32 -c "import sys" >nul 2>&1 && set "PY=py -3-32"
)
if not defined PY set "PY=python"
