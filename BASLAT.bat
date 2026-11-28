@echo off
REM LCMS Eval - ilk çalıştırmada gerekli kütüphaneleri kurar, sonra programı açar.
cd /d "%~dp0"
py -m pip install -q -r requirements.txt
py run_app.py %*
pause
