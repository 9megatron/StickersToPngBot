import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message

from config import config
from utils.cache import cache
from utils.limits import limiter

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/bot.log'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

# Создаём директорию для логов и загрузок
os.makedirs("logs", exist_ok=True)
os.makedirs("downloads", exist_ok=True)


async def main():
    """Главная функция запуска бота"""
    
    if not config.bot_token:
        logger.error("BOT_TOKEN не найден в переменных окружения!")
        print("\n❌ Ошибка: TOKEN бота не найден!\n")
        print("Создай бота через @BotFather и добавь токен в .env файл:")
        print("BOT_TOKEN=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ\n")
        return
    
    # Инициализируем бота и диспетчер
    bot = Bot(token=config.bot_token, parse_mode='HTML')
    dp = Dispatcher()
    
    # Подключаем роутеры
    from handlers.start import router as start_router
    from handlers.audio import router as audio_router
    from handlers.sticker import router as sticker_router
    
    dp.include_router(start_router)
    dp.include_router(audio_router)
    dp.include_router(sticker_router)
    
    # Добавляем обработчик для инлайн-режима
    @dp.inline_query()
    async def inline_handler(query: types.InlineQuery):
        """Обработка инлайн-запросов"""
        args = query.query.lower().strip()
        
        if args.startswith("audio"):
            results = [
                types.InlineQueryResultArticle(
                    id="1",
                    title="🎵 Конвертировать видео в аудио",
                    input_message_content=types.InputTextMessageContent(
                        message_text="Привет! Пришли мне ссылку на видео с TikTok или Instagram, и я извлеку музыку для тебя!"
                    )
                )
            ]
            await query.answer(results, cache_time=0)
            
        elif args.startswith("sticker"):
            results = [
                types.InlineQueryResultArticle(
                    id="2",
                    title="🖼️ Конвертировать стикер",
                    input_message_content=types.InputTextMessageContent(
                        message_text="Пришли мне стикер из Telegram, и я конвертирую его в PNG или GIF!"
                    )
                )
            ]
            await query.answer(results, cache_time=0)
        else:
            results = [
                types.InlineQueryResultArticle(
                    id="main",
                    title="ZvukiBot",
                    description="Конвертируй видео в аудио и стикеры в PNG/GIF",
                    input_message_content=types.InputTextMessageContent(
                        message_text="Выбери что нужно ↓"
                    ),
                    reply_markup=types.InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                types.InlineKeyboardButton(
                                    text="🎵 Аудио",
                                    switch_inline_query="audio"
                                )
                            ],
                            [
                                types.InlineKeyboardButton(
                                    text="🖼️ Стикер",
                                    switch_inline_query="sticker"
                                )
                            ]
                        ]
                    )
                )
            ]
            await query.answer(results, cache_time=0)
    
    # Бдж-обработчик ошибок
    @dp.errors_handler()
    async def handle_error(update: types.Update, exception: Exception):
        logger.error(f"Ошибка: {exception}")
        return True
    
    # Запускаем бота
    try:
        logger.info("Бот запущен!")
        print("\n✅ Бот запущен успешно!\n")
        print(f"Публичный адрес: t.me/{(await bot.get_me()).username}")
        print("\n📱 Команды:\n")
        print("  /start  — Главное меню")
        print("  /audio   — Конвертировать видео в аудио")
        print("  /sticker — Конвертировать стикер\n")
        
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await cache.redis.close()


if __name__ == "__main__":
    asyncio.run(main())