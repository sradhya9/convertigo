@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Convertigo.ps1"
if errorlevel 1 (
    echo.
    echo Installation failed. Check the messages above.
    pause
    exit /b 1
)
echo.
echo Convertigo has been installed and launched in the system tray!
echo Hold Ctrl + Drag supported files in Windows File Explorer to open the radial menu.
timeout /t 4 >nul
