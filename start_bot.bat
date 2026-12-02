@echo off
chcp 65001 >nul
title ZvukiBot

:: ==========================================
:: Автоматический запуск ZvukiBot
:: ==========================================

echo ╔══════════════════════════════════════╗
echo ║        ZvukiBot - Автозапуск         ║
echo ╚══════════════════════════════════════╝
echo.

:: --- Путь к ffmpeg (WinGet) ---
set "FFMPEG_PATH=C:\Users\megatron\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin"

:: Проверяем наличие ffmpeg
if not exist "%FFMPEG_PATH%\ffmpeg.exe" (
    echo ⚠️  ffmpeg не найден по пути: %FFMPEG_PATH%
    echo    Попробуем найти в PATH...
    where ffmpeg >nul 2>&1
    if errorlevel 1 (
        echo ❌ ffmpeg НЕ найден в системе!
        echo    Установите ffmpeg: winget install Gyan.FFmpeg
        echo    Или укажите правильный путь в этом файле.
        pause
        exit /b 1
    )
) else (
    echo ✅ ffmpeg найден: %FFMPEG_PATH%\ffmpeg.exe
    :: Добавляем ffmpeg в PATH для текущей сессии
    set "PATH=%FFMPEG_PATH%;%PATH%"
)

echo.

:: --- Проверка Python ---
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python не найден в PATH!
    echo    Установите Python 3.11+ и добавьте в PATH.
    pause
    exit /b 1
)
echo ✅ Python: 
python --version

:: --- Проверка .env ---
if not exist ".env" (
    echo.
    echo ⚠️  Файл .env не найден!
    echo    Создаю из примера...
    if exist ".env.example" (
        copy .env.example .env >nul
        echo ✅ Создан .env из .env.example
    ) else (
        echo ❌ .env.example тоже не найден!
        pause
        exit /b 1
    )
)

:: --- Проверка BOT_TOKEN ---
for /f "tokens=2 delims==" %%a in ('findstr /r "^BOT_TOKEN=" .env 2^>nul') do set "BOT_TOKEN=%%a"
if "%BOT_TOKEN%"=="" (
    echo.
    echo ❌ BOT_TOKEN не задан в .env!
    echo    Откройте .env и вставьте токен от @BotFather
    echo    BOT_TOKEN=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ
    pause
    exit /b 1
)
if "%BOT_TOKEN%"=="your_bot_token_here" (
    echo.
    echo ❌ BOT_TOKEN всё ещё равен заглушке!
    echo    Откройте .env и замените на реальный токен от @BotFather
    pause
    exit /b 1
)
echo ✅ BOT_TOKEN задан

:: --- Создание папок ---
if not exist "data" mkdir data
if not exist "downloads" mkdir downloads
if not exist "logs" mkdir logs
echo ✅ Папки готовы

:: --- Проверка зависимостей ---
echo.
echo 🔍 Проверка зависимостей...
python -c "import aiogram, sqlalchemy, yt_dlp, PIL, structlog" >nul 2>&1
if errorlevel 1 (
    echo ⚠️  Не все зависимости установлены.
    echo    Устанавливаю...
    pip install -r requirements.txt --quiet
    if errorlevel 1 (
        echo ❌ Ошибка установки зависимостей!
        pause
        exit /b 1
    )
)
echo ✅ Зависимости OK

:: --- Инициализация БД ---
echo.
echo 🗄️  Инициализация базы данных...
python -c "import asyncio; from bot.database import init_db; asyncio.run(init_db())" >nul 2>&1
if errorlevel 1 (
    echo ⚠️  Ошибка инициализации БД (возможно, уже инициализирована)
) else (
    echo ✅ База данных готова
)

:: --- Запуск бота ---
echo.
echo ══════════════════════════════════════
echo 🚀 Запуск ZvukiBot...
echo ══════════════════════════════════════
echo.
echo Нажмите Ctrl+C для остановки
echo.

python main.py

:: --- Обработка выхода ---
echo.
echo ══════════════════════════════════════
if errorlevel 1 (
    echo ❌ Бот остановлен с ошибкой (код %errorlevel%)
) else (
    echo 👋 Бот остановлен пользователем
)
echo ══════════════════════════════════════
pause
