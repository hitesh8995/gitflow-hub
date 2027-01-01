@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (echo Python launcher required. Install Python 3.10+ from python.org. & pause & exit /b 1)
py -3 -m venv .build-venv || goto fail
call .build-venv\Scripts\activate.bat || goto fail
python -m pip install pyinstaller || goto fail
python -m PyInstaller --noconfirm --clean --onefile --windowed --name GitFlowHub app.py || goto fail
echo Built: %CD%\dist\GitFlowHub.exe
pause
exit /b 0
:fail
echo Build failed. Check the error above.
pause
exit /b 1
