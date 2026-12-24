@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

if exist "%USERPROFILE%\anaconda3\python.exe" (
    "%USERPROFILE%\anaconda3\python.exe" "app.py"
) else if exist "C:\ProgramData\anaconda3\python.exe" (
    "C:\ProgramData\anaconda3\python.exe" "app.py"
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        py "app.py"
    ) else (
        python "app.py"
    )
)

pause
