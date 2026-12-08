@echo off
rem Runs only the sensitivity analysis on the worst-case scenario.
rem Output: wyniki\dane\sensitivity_worst_case.csv, log in wyniki\log_wrazliwosc_najgorszy.txt.
cd /d "%~dp0"
if not exist wyniki mkdir wyniki
set LOG=wyniki\log_wrazliwosc_najgorszy.txt
set MPLBACKEND=Agg
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
call "%USERPROFILE%\miniconda3\Scripts\activate.bat" ewakuacja
echo START %DATE% %TIME% > %LOG%
python -m pytest tests -q >> %LOG% 2>&1
echo ===== SENSITIVITY WORST CASE %TIME% >> %LOG%
python experiments.py sensitivity worst_case >> %LOG% 2>&1
echo ===== DONE %DATE% %TIME% >> %LOG%
