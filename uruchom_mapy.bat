@echo off
rem Runs the spatial (raster and zonal) analysis: 6 scenarios x 30 runs.
rem Output: wyniki\dane\strefy.csv, wyniki\dane\rastry\, wyniki\wykresy\mapa_*.png; log in wyniki\log_mapy.txt.
cd /d "%~dp0"
if not exist wyniki mkdir wyniki
set LOG=wyniki\log_mapy.txt
set MPLBACKEND=Agg
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
call "%USERPROFILE%\miniconda3\Scripts\activate.bat" ewakuacja
echo START %DATE% %TIME% > %LOG%
python spatial_maps.py >> %LOG% 2>&1
echo ===== DONE %DATE% %TIME% >> %LOG%
