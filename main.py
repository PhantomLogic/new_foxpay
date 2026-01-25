import asyncio
import logging
import sys
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from config import Config

# Настройка логгера
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('exchange_bot.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# Добавим отладочную информацию о загрузке модулей
logger.info("=" * 50)
logger.info("🦊 FOX Exchange Bot v2.0 - Загрузка модулей")
logger.info("=" * 50)

try:
    from handlers.common import router as common_router
    logger.info("✅ Загружен handlers.common")
except Exception as e:
    logger.error(f"❌ Ошибка загрузки handlers.common: {e}")
    sys.exit(1)

try:
    from handlers.client import router as client_router
    logger.info("✅ Загружен handlers.client")
except Exception as e:
    logger.error(f"❌ Ошибка загрузки handlers.client: {e}")
    sys.exit(1)

try:
    from handlers.manager import router as manager_router
    logger.info("✅ Загружен handlers.manager")
except Exception as e:
    logger.error(f"❌ Ошибка загрузки handlers.manager: {e}")
    sys.exit(1)

try:
    from handlers.admin import router as admin_router
    logger.info("✅ Загружен handlers.admin")
except Exception as e:
    logger.error(f"❌ Ошибка загрузки handlers.admin: {e}")
    sys.exit(1)

async def main():
    logger.info("=" * 50)
    logger.info("🦊 FOX Exchange Bot v2.0 - Запуск")
    logger.info("=" * 50)
    
    if not Config.BOT_TOKEN:
        logger.error("❌ ERROR: BOT_TOKEN not found in .env file!")
        logger.error("Создайте .env файл с BOT_TOKEN=ваш_токен")
        return
    
    logger.info(f"✅ Bot token loaded")
    logger.info(f"📊 Database: {Config.DATABASE_URL}")
    logger.info(f"👑 Admin IDs: {Config.ADMIN_IDS}")
    
    # Инициализация базы
    from database import Database
    db = Database()
    
    try:
        logger.info("🔌 Тестируем подключение к базе данных...")
        await db.init()
        logger.info("✅ Подключение к базе данных успешно")
    except Exception as e:
        logger.error(f"❌ Ошибка подключения к базе: {e}")
        return
    
    # Запускаем обновление курса в фоне
    try:
        from services.rate_service import RateService
        rate_service = RateService()
        asyncio.create_task(rate_service.start_background_update())
        logger.info("✅ Сервис курсов запущен")
    except Exception as e:
        logger.error(f"⚠️ Ошибка запуска сервиса курсов: {e}")
    
    # Инициализация бота
    bot = Bot(
        token=Config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    
    # Создаем диспетчер
    dp = Dispatcher(storage=MemoryStorage())
    
    # Регистрируем роутеры в правильном порядке
    dp.include_router(admin_router)
    dp.include_router(manager_router)
    dp.include_router(client_router)
    dp.include_router(common_router)
    
    logger.info("🤖 Bot starting...")
    logger.info("-" * 50)
    logger.info("🦊 FOX Exchange готов к работе!")
    logger.info("=" * 50)
    
    # Запуск бота
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())