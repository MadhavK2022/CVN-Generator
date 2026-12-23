@echo off
rem Rebuilds CVN_Generator.exe after a change to cvn.py, app.ico or version_info.txt.
cd /d "%~dp0"
set W=%TEMP%\cvn_build
if not exist "%W%\venv" python -m venv "%W%\venv" || exit /b 1
"%W%\venv\Scripts\python.exe" -m pip install -q pyinstaller || exit /b 1
"%W%\venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --console --noupx --name CVN_Generator --icon "%~dp0app.ico" --version-file "%~dp0version_info.txt" --distpath "%W%\dist" --workpath "%W%\build" --specpath "%W%" cvn.py || exit /b 1
copy /y "%W%\dist\CVN_Generator.exe" "%~dp0" >nul || (echo Close CVN_Generator.exe and run this again. & exit /b 1)
echo Done.
