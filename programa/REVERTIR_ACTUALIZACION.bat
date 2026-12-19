@echo off
cd /d "%~dp0"
call "%~dp0_python.bat"
%PY% actualizar.py --revertir
