@echo off
chcp 65001 >nul
title ZvukiBot DEV

:: Быстрый запуск для разработки (минимум проверок)

set "FFMPEG_PATH=C:\Users\megatron\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin"
set "PYTHON_EXE=C:\Users\megatron\AppData\Local\Python\pythoncore-3.14-64\python.exe"
set "PATH=%FFMPEG_PATH%;%PATH%"

if not exist "data" mkdir data
if not exist "downloads" mkdir downloads
if not exist "logs" mkdir logs

echo ==========================================
echo ZvukiBot DEV rezhim
echo ==========================================
echo Nazhmite Ctrl+C dlya ostanovki
echo.

"%PYTHON_EXE%" main.py

pause