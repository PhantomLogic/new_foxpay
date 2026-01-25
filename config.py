import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    BOT_TOKEN = os.getenv("BOT_TOKEN")
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./fox_exchange_final.db")
    
    if DATABASE_URL and DATABASE_URL.startswith("DATABASE_URL="):
        DATABASE_URL = DATABASE_URL.split("=", 1)[1]
    
    MIN_RUB_AMOUNT = 1000
    MAX_RUB_AMOUNT = 100000
    DEFAULT_MARKUP_RUB = 2.00  # Наценка в рублях (например, 2 рубля к каждому доллару)
    
    CLAIM_EXPIRE_MINUTES = 30
    RATE_LOCK_MINUTES = 30
    
    ROLE_CLIENT = "client"
    ROLE_MANAGER = "manager"
    ROLE_ADMIN = "admin"
    
    ADMIN_IDS = [6608276899]
    
    MANAGER_CHAT_ID = os.getenv("MANAGER_CHAT_ID")
    APPROVED_CHAT_ID = os.getenv("APPROVED_CHAT_ID")
    
    RATE_API_URL = "https://moscaex.online/api2/usdt_rate"
    RATE_CACHE_MINUTES = 1
    
    AVAILABLE_BANKS = {
        "tinkoff": "Тинькофф",
    }
    
    REQUIRE_SMS = True