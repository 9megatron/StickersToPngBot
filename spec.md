# StickersToPngBot — Technical Specification

## Overview

**StickersToPngBot** — Telegram-бот для конвертации стикеров в изображения (PNG/GIF), пригодные для видеомонтажа, дизайна и архивации.

- **Username**: @stickertopicturebot
- **Stack**: Python 3.11+, aiogram 3.x, SQLAlchemy 2.0, SQLite, ffmpeg, Pillow
- **Deployment**: Docker / bare metal
- **Architecture**: Modular, async, layered (handlers → services → database)

---

## Core Functionality

### Input → Output Matrix

| Input Sticker Type | Telegram Format | Output Format | Use Case |
|-------------------|-----------------|---------------|----------|
| Static sticker | WebP / 1-frame WebM / static TGS | **PNG** (RGBA, lossless document) | Video editing, design, memes |
| Animated sticker | WebP (multi-frame) | **GIF** (looped, palettegen, alpha) | Video editing, web, messengers |
| Video sticker | WebM (VP9 alpha) / MP4 | **GIF** (looped, up to 25fps, palettegen) | Video editing, web |
| Lottie (TGS) | `.tgs` (gzipped JSON) | **GIF** (512px via `rlottie-python`) / **PNG** if static | Video editing, web |
| Animated emoji | Custom Emoji (`.tgs` / `.webm` / `.webp`) | **GIF on green chromakey (`#00FF00`)** | Video editing, chroma keying |

### Processing Pipeline

```
User sends sticker or custom emoji
       │
       ▼
Download via Telegram Bot API (file_id / getCustomEmojiStickers)
       │
       ▼
Detect format via magic bytes (not filename!) + motion check across frames
       │
       ├── Static (WebP / 1-frame WebM / static TGS) → lossless RGBA PNG
       ├── Animated (WebP / WebM VP9 alpha / MP4 / TGS) → palettegen+paletteuse GIF
       └── Animated custom emoji → GIF composited on #00FF00 chromakey
       │
       ▼
Upload as Document via Telegram Bot API (no JPEG / MP4 re-encoding)
       │
       ▼
Cache file_id by file_unique_id + mode (:v2:std / :v2:ck)
       │
       ▼
Send result to user with inline keyboard (retry / share / delete)
```

---

## Architecture

### Layer Structure

```
bot/
├── main.py              # Entry point, lifespan, middleware, routers
├── config.py            # Pydantic Settings (env-driven)
├── database/
│   ├── models.py        # SQLAlchemy 2.0 ORM models
│   ├── crud.py          # Async DB operations
│   └── connection.py    # Async engine, session maker
├── handlers/
│   ├── menu.py          # /start, /help, /sticker, /stats, callbacks
│   ├── sticker.py       # Sticker message handler
│   └── admin.py         # Admin panel (stats, users, cache, broadcast)
├── keyboards/
│   └── menus.py         # Reply/Inline keyboards (sticker-only)
├── middleware/
│   └── logging_middleware.py  # Logging, throttling, user tracking
├── services/
│   ├── cache.py         # StickerCacheService (file_id caching)
│   ├── rate_limit.py    # RateLimitService (per-minute/hour/day)
│   └── sticker_converter.py   # Core conversion logic (ffmpeg/Pillow)
└── utils/
    ├── helpers.py       # Formatting, file format detection
    └── validators.py    # Sticker validation
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Async throughout** | aiogram 3.x is fully async; no blocking I/O |
| **SQLite + SQLAlchemy 2.0** | Zero-config, file-based, perfect for single-instance bot |
| **file_unique_id as cache key** | Telegram guarantees uniqueness across sessions; survives bot restarts |
| **Magic bytes detection** | Telegram may send WebM as .webp; extension unreliable |
| **FSInputFile + BufferedInputFile fallback** | aiogram 3.x requires InputFile; FSInputFile fails on some paths |
| **ffmpeg subprocess (not ffmpeg-python)** | ffmpeg-python broken on Python 3.14; subprocess is stable |
| **DEBUG=true disables rate limits** | Easy local testing without waiting |
| **No Redis** | SQLite handles cache + rate limits; one less dependency |

---

## Database Schema

### Tables

| Table | Purpose | Key Fields |
|-------|---------|------------|
| `users` | User registry, stats | `id` (TG id), `username`, `request_count_total`, `cache_hits` |
| `sticker_cache` | file_id cache | `file_unique_id` (PK), `file_id`, `is_animated`, `is_video`, `expires_at` |
| `rate_limits` | Per-user limits | `user_id` (PK), minute/hour/day counters, window starts, blocked flag |
| `bot_logs` | Audit trail | `id`, `user_id`, `level`, `event_type`, `message`, `meta_data` |

### Caching Strategy

- **Key**: `file_unique_id` (Telegram's immutable file identifier)
- **Value**: `file_id` (mutable, but stable within session)
- **TTL**: 365 days (`STICKER_CACHE_TTL_DAYS`)
- **Hit flow**: User sends sticker → check cache → if hit, instant `answer_photo/animation` with cached `file_id`

---

## Configuration

### Required Environment Variables

```env
BOT_TOKEN=123456:ABC-DEF...           # Required, from @BotFather
DATABASE_URL=sqlite+aiosqlite:///./data/bot.db
```

### Optional (with defaults)

```env
# Rate limits (disabled when DEBUG=true)
RATE_LIMIT_RPM=5
RATE_LIMIT_RPH=20
RATE_LIMIT_RPD=50

# Cache
CACHE_TTL_DAYS=30
STICKER_CACHE_TTL_DAYS=365

# Admin
ADMIN_IDS=123456789,987654321

# Logging
LOG_LEVEL=INFO
LOG_FORMAT=console
DEBUG=true
```

---

## Running the Bot

### Local Development

```bash
# Windows
run_dev.bat          # Quick start (minimal checks)

# Or manually
cd G:\zvukibot
set PATH=C:\path\to\ffmpeg\bin;%PATH%
python main.py
```

### Docker

```bash
docker-compose up -d --build
docker-compose logs -f
```

### Production (systemd)

```ini
# /etc/systemd/system/stickers-bot.service
[Unit]
Description=StickersToPngBot
After=network.target

[Service]
Type=simple
User=botuser
WorkingDirectory=/opt/stickers-bot
ExecStart=/opt/stickers-bot/venv/bin/python main.py
Restart=always
Environment=PATH=/opt/stickers-bot/venv/bin:/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=multi-user.target
```

---

## Testing Checklist

Before deploying changes, verify:

- [ ] Static WebP → PNG (transparent, correct dimensions)
- [ ] Animated WebP → GIF (looped, 15fps, preserves frames)
- [ ] WebM sticker → GIF (scaled to 512px width, 15fps)
- [ ] MP4 sticker → GIF (same)
- [ ] TGS → graceful error message
- [ ] Cache hit: second send of same sticker = instant (<200ms)
- [ ] Rate limits: DEBUG=false blocks after 5/min, 20/hour, 50/day
- [ ] DEBUG=true bypasses all limits
- [ ] Admin panel: /admin shows stats, users, cache clear, broadcast
- [ ] Inline keyboard: "Retry", "Share", "Delete" work
- [ ] Docker build passes, bot starts in container

---

## Extending the Bot

### Adding New Sticker Format

1. **Update `detect_file_format()`** in `bot/utils/helpers.py` — add magic bytes
2. **Update `validate_sticker_format()`** in `bot/utils/validators.py` — allow new extension
3. **Add converter method** in `StickerConverterService` — `newformat_to_gif/png()`
4. **Register in `convert_sticker()`** — route by extension

### Adding User-Facing Feature

1. Create handler in `bot/handlers/`
2. Register router in `bot/main.py`
3. Add keyboard in `bot/keyboards/menus.py`
3. Update `README.md` and this `spec.md`

---

## Common Issues & Fixes

| Issue | Cause | Fix |
|-------|-------|-----|
| `fsinputfile` validation error | aiogram 3.x needs `FSInputFile` or `BufferedInputFile` | Use `FSInputFile(path)` + fallback to `BufferedInputFile(data)` |
| `ffmpeg-python` AttributeError | Package broken on Python 3.14+ | Use `subprocess.run(["ffmpeg", ...])` directly |
| `yt-dlp` 32KB files | TikTok returns preview only | Use `bv*+ba` format selector + `merge_output_format=mp4` |
| `FSInputFile` not found | File path invalid / permissions | Fallback to `BufferedInputFile` with file bytes |
| SQLite "database locked" | Concurrent access | Use `NullPool` + `check_same_thread=False` |

---

## File Tree (Final)

```
StickersToPngBot/
├── .env                          # Secrets (gitignored)
├── .env.example                  # Template
├── .gitignore
├── README.md
├── spec.md                       # THIS FILE
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── alembic/
│   ├── env.py
│   ├── alembic.ini
│   └── versions/001_initial.py
├── bot/
│   ├── __init__.py               # Exports all public API
│   ├── main.py                   # App entry point
│   ├── config.py                 # Pydantic Settings
│   ├── database/
│   │   ├── __init__.py
│   │   ├── models.py             # User, StickerCache, RateLimit, BotLog
│   │   ├── crud.py               # Async DB ops
│   │   └── connection.py         # Engine, session maker
│   ├── handlers/
│   │   ├── __init__.py
│   │   ├── menu.py               # /start, /help, /sticker, /stats
│   │   ├── sticker.py            # Sticker message handler
│   │   └── admin.py              # Admin panel
│   ├── keyboards/
│   │   ├── __init__.py
│   │   └── menus.py              # Reply/Inline keyboards
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── logging_middleware.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── cache.py
│   │   ├── rate_limit.py
│   │   └── sticker_converter.py
│   └── utils/
│       ├── __init__.py
│       ├── helpers.py
│       └── validators.py
├── alembic.ini
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── run_dev.bat
├── start_bot.bat
└── spec.md
```

---

## Contact / Handoff Notes

- **Bot token**: In `.env` (not in repo)
- **Admin IDs**: Set in `.env` as comma-separated list
- **ffmpeg path**: Must be in PATH (WinGet: `C:\Users\<user>\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_...\bin`)
- **Python**: 3.11+ (3.14 works but needs pre-release packages)
- **DB migration**: `python scripts/run_migrations.py` (creates tables on first run)

---

*Document version: 1.0 | Last updated: 2024-12-02 | Bot version: 2.0 (sticker-only)*