@echo off
rem Runs tests, validation, experiments (with sensitivity analysis) and spatial maps.
rem Output is written to wyniki\log_obliczen.txt. Double-click to run.
cd /d "%~dp0"
if not exist wyniki mkdir wyniki
set LOG=wyniki\log_obliczen.txt
set MPLBACKEND=Agg
set PYTHONIOENCODING=utf-8
call "%USERPROFILE%\miniconda3\Scripts\activate.bat" ewakuacja
echo START %DATE% %TIME% > %LOG%
python --version >> %LOG% 2>&1
python -c "import mesa; print('mesa', mesa.__version__)" >> %LOG% 2>&1
echo ===== PYTEST %TIME% >> %LOG%
python -m pytest tests -q >> %LOG% 2>&1
echo ===== VALIDATION %TIME% >> %LOG%
python validation.py >> %LOG% 2>&1
echo ===== EXPERIMENTS %TIME% >> %LOG%
python experiments.py >> %LOG% 2>&1
echo ===== SPATIAL MAPS %TIME% >> %LOG%
python spatial_maps.py >> %LOG% 2>&1
echo ===== DONE %DATE% %TIME% >> %LOG%
