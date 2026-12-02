# ZvukiBot 🎵🖼

Telegram-бот для извлечения аудио из видео (TikTok, Instagram Reels, YouTube Shorts) и конвертации стикеров в PNG/GIF.

## Возможности

- 🎵 **Видео → Аудио**: Пришли ссылку на TikTok, Instagram Reels или YouTube Shorts — получишь MP3 с музыкой
- 🖼 **Стикер → PNG/GIF**: Перешли любой стикер — получишь картинку (PNG для статичных, GIF для анимированных/видео)
- ⚡ **Кэширование**: Повторные запросы работают мгновенно через Telegram file_id
- 🛡 **Rate Limiting**: Защита от спама (лимиты в минуту/час/день)
- 📊 **Статистика**: `/stats` показывает твою активность
- 👑 **Админка**: `/admin` для владельцев бота

## Быстрый старт

### 1. Клонируй и настрой

```bash
git clone <repo>
cd zvukibot
cp .env.example .env
# Отредактируй .env и добавь BOT_TOKEN
```

### 2. Запуск локально

```bash
# Установи зависимости
pip install -r requirements.txt

# Запусти бота
python main.py
```

### 3. Запуск в Docker

```bash
docker-compose up -d --build

# Логи
docker-compose logs -f

# Остановка
docker-compose down
```

## Получение токена

1. Напиши [@BotFather](https://t.me/BotFather) в Telegram
2. Отправь `/newbot`
3. Следуй инструкциям и скопируй токен
4. Вставь в `.env`: `BOT_TOKEN=123456:ABC-DEF...`

## Поддерживаемые платформы

| Платформа | Пример ссылки |
|-----------|---------------|
| TikTok | `https://tiktok.com/@user/video/123`, `https://vm.tiktok.com/xyz` |
| Instagram Reels | `https://instagram.com/reel/abc` |
| YouTube Shorts | `https://youtube.com/shorts/def` |

## Команды

| Команда | Описание |
|---------|----------|
| `/start` | Главное меню |
| `/audio` | Конвертировать видео в аудио |
| `/sticker` | Конвертировать стикер |
| `/stats` | Моя статистика |
| `/help` | Помощь |
| `/admin` | Админ-панель (только для админов) |

## Конфигурация (.env)

```env
# Обязательно
BOT_TOKEN=your_token_here

# Опционально
RATE_LIMIT_RPM=5        # Запросов в минуту
RATE_LIMIT_RPH=20       # Запросов в час
RATE_LIMIT_RPD=50       # Запросов в день
MAX_VIDEO_DURATION=600  # Макс. длина видео (сек)
MAX_FILE_SIZE_MB=50     # Макс. размер файла (MB)
CACHE_TTL_DAYS=30       # TTL кэша аудио (дни)
ADMIN_IDS=123,456       # ID админов через запятую
YTDLP_PROXY=            # Прокси для yt-dlp (опционально)
LOG_LEVEL=INFO          # DEBUG, INFO, WARNING, ERROR
```

## Архитектура

```
zvukibot/
├── bot/
│   ├── main.py              # Точка входа
│   ├── config.py            # Настройки (pydantic-settings)
│   ├── database/
│   │   ├── models.py        # SQLAlchemy модели
│   │   ├── connection.py    # Подключение к БД
│   │   └── crud.py          # Операции с БД
│   ├── handlers/
│   │   ├── menu.py          # Меню и навигация
│   │   ├── audio.py         # Видео → Аудио
│   │   ├── sticker.py       # Стикер → PNG/GIF
│   │   └── admin.py         # Админка
│   ├── services/
│   │   ├── cache.py         # Кэш (SQLite + file_id)
│   │   ├── rate_limit.py    # Rate limiting
│   │   ├── downloader.py    # yt-dlp обёртка
│   │   └── sticker_converter.py  # Конвертация стикеров
│   ├── middleware/
│   │   └── logging_middleware.py  # Логирование, троттлинг
│   ├── keyboards/
│   │   └── menus.py         # Клавиатуры
│   └── utils/
│       ├── helpers.py       # Утилиты для URL, форматирования
│       └── validators.py    # Валидация
├── data/                    # SQLite БД (volume)
├── downloads/               # Временные файлы (volume)
├── logs/                    # Логи (volume)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Технологии

- **Python 3.11+** / **aiogram 3.x** — асинхронный Telegram Bot API
- **SQLAlchemy 2.0** + **aiosqlite** — асинхронная ORM для SQLite
- **yt-dlp** — загрузка видео с TikTok, Instagram, YouTube
- **ffmpeg** — извлечение аудио, конвертация видео в GIF
- **Pillow** + **imageio** — работа с изображениями
- **structlog** — структурированное логирование
- **pydantic-settings** — конфигурация через .env

## Деплой на VPS

```bash
# На сервере
git clone <repo>
cd zvukibot
cp .env.example .env
nano .env  # добавь токен

# Запуск
docker-compose up -d --build

# Автозапуск при ребуте (systemd)
# Создай /etc/systemd/system/zvukibot.service:
# [Unit]
# Description=ZvukiBot
# After=network.target
# [Service]
# Type=simple
# User=root
# WorkingDirectory=/root/zvukibot
# ExecStart=/usr/bin/docker-compose up
# Restart=always
# [Install]
# WantedBy=multi-user.target

# systemctl enable zvukibot
# systemctl start zvukibot
```

## Лимиты Telegram Bot API

- Макс. размер файла: **50 MB**
- Макс. длина аудио: **не ограничена** (но файл ≤ 50 MB)
- Лимиты запросов: **30 сообщений/сек** на бота

## Юридическое ⚠️

Скачивание контента с TikTok/Instagram может нарушать их ToS. Используй бот только для личных целей. Автор не несет ответственности за использование.

## Лицензия

MIT
