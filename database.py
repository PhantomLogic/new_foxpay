from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import Column, Integer, String, DECIMAL, DateTime, Boolean, ForeignKey, Text, Enum, BigInteger
from sqlalchemy.sql import func
from datetime import datetime, timedelta, timezone
import enum
from config import Config

Base = declarative_base()

class ClaimStatus(enum.Enum):
    NEW = "new"
    AWAITING_ADMIN_REVIEW = "awaiting_admin_review"
    ADMIN_APPROVED = "admin_approved"
    AWAITING_PAYMENT = "awaiting_payment"
    PAYMENT_UPLOADED = "payment_uploaded"
    AWAITING_SMS = "awaiting_sms"
    SMS_VERIFIED = "sms_verified"
    AWAITING_USDT = "awaiting_usdt"
    COMPLETED = "completed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    
    def get_display_name(self):
        status_names = {
            "new": "🆕 Новая",
            "awaiting_admin_review": "👑 На проверке у админа", 
            "admin_approved": "✅ Одобрена админом",
            "awaiting_payment": "💳 Ожидает оплаты",
            "payment_uploaded": "📸 Фото оплаты отправлено",
            "awaiting_sms": "📱 Ожидает SMS код",
            "sms_verified": "✅ SMS подтвержден",
            "awaiting_usdt": "💼 Ожидает кошелек",
            "completed": "🎉 Завершена",
            "rejected": "❌ Отклонена",
            "expired": "⏰ Истекла",
            "cancelled": "🚫 Отменена"
        }
        return status_names.get(self.value, self.value)

class ExchangeClaim(Base):
    __tablename__ = "exchange_claims"
    
    id = Column(Integer, primary_key=True)
    claim_number = Column(String(50), unique=True, nullable=False)
    rub_amount = Column(DECIMAL(15, 2), nullable=False)
    usdt_amount = Column(DECIMAL(15, 8), nullable=False)
    display_rate = Column(DECIMAL(10, 4), nullable=False)  # Курс для клиента (базовый + наценка)
    base_rate = Column(DECIMAL(10, 4), nullable=False)     # Базовый курс без наценки
    markup = Column(DECIMAL(10, 4), nullable=False, default=2.00)  # НАЦЕНКА В РУБЛЯХ
    profit_usdt = Column(DECIMAL(15, 8), default=0)
    profit_rub = Column(DECIMAL(15, 2), default=0)
    status = Column(Enum(ClaimStatus), default=ClaimStatus.NEW)
    client_username = Column(String(100))
    client_user_id = Column(BigInteger, nullable=False)
    client_bank = Column(String(50))
    client_wallet = Column(String(35))
    payment_screenshot = Column(String(500))
    payment_comment = Column(Text)
    sms_code = Column(String(10))
    sms_verified = Column(Boolean, default=False)
    admin_id = Column(BigInteger)
    manager_id = Column(BigInteger)
    confirmed_by = Column(BigInteger)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    rate_locked_until = Column(DateTime(timezone=True))
    expires_at = Column(DateTime(timezone=True))
    
    # Обязательные колонки с default значениями
    admin_notification_sent = Column(Boolean, default=False, nullable=False)
    admin_notified_message_id = Column(BigInteger)
    manager_notification_sent = Column(Boolean, default=False, nullable=False)
    manager_notified_message_id = Column(BigInteger)
    approved_chat_message_id = Column(BigInteger)
    completed_at = Column(DateTime(timezone=True))
    cash_withdrawn_at = Column(DateTime(timezone=True))
    usdt_sent_at = Column(DateTime(timezone=True))
    rejected_by = Column(BigInteger)  # Кто отклонил заявку
    rejected_reason = Column(Text)    # Причина отклонения
    rejected_at = Column(DateTime(timezone=True))  # Когда отклонили

    def calculate_profit(self):
        """Рассчитать прибыль в рублях"""
        from decimal import Decimal, ROUND_HALF_UP
        try:
            if self.base_rate and self.display_rate and self.rub_amount:
                # Сколько USDT получили бы по базовому курсу
                usdt_at_base_rate = self.rub_amount / self.base_rate
                
                # Сколько USDT получили по курсу с наценкой
                usdt_at_display_rate = self.rub_amount / self.display_rate
                
                # Прибыль в USDT = разница
                self.profit_usdt = usdt_at_base_rate - usdt_at_display_rate
                
                # Прибыль в RUB = прибыль в USDT * базовый курс
                self.profit_rub = self.profit_usdt * self.base_rate
                
                # Округление
                self.profit_usdt = self.profit_usdt.quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
                self.profit_rub = self.profit_rub.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        except Exception as e:
            print(f"Ошибка расчета прибыли: {e}")

class SystemSettings(Base):
    __tablename__ = "system_settings"
    
    id = Column(Integer, primary_key=True)
    key = Column(String(50), unique=True, nullable=False)
    value = Column(String(500), nullable=False)
    description = Column(Text)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class AuthToken(Base):
    __tablename__ = "auth_tokens"
    
    id = Column(Integer, primary_key=True)
    token = Column(String(64), unique=True, nullable=False)
    role = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    created_by = Column(BigInteger)
    is_active = Column(Boolean, default=True)
    expires_at = Column(DateTime(timezone=True))
    user_id = Column(BigInteger)

class DailyStats(Base):
    __tablename__ = "daily_stats"
    
    id = Column(Integer, primary_key=True)
    date = Column(DateTime, nullable=False, unique=True)
    total_claims = Column(Integer, default=0)
    completed_claims = Column(Integer, default=0)
    rejected_claims = Column(Integer, default=0)
    total_rub = Column(DECIMAL(15, 2), default=0)
    total_usdt = Column(DECIMAL(15, 8), default=0)
    total_profit_usdt = Column(DECIMAL(15, 8), default=0)
    total_profit_rub = Column(DECIMAL(15, 2), default=0)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class Database:
    def __init__(self):
        self.engine = None
        self.async_session_maker = None
    
    async def init(self):
        """Инициализация базы данных"""
        if self.async_session_maker:
            return
        
        db_url = Config.DATABASE_URL
        
        # Очищаем строку подключения
        if db_url and db_url.startswith("DATABASE_URL="):
            db_url = db_url.split("=", 1)[1]
        
        if db_url:
            db_url = db_url.strip().strip('"').strip("'")
        
        if not db_url:
            db_url = "sqlite+aiosqlite:///./fox_exchange_final.db"
        
        # Добавляем asyncpg для PostgreSQL если нужно
        if "postgresql://" in db_url and "+asyncpg" not in db_url:
            db_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
        
        print(f"📊 Подключаемся к базе: {db_url}")
        
        self.engine = create_async_engine(db_url)
        self.async_session_maker = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )
        
        # Создаем таблицы
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        
        # Создаем дефолтные настройки если их нет
        await self.create_default_settings()
        
        print("✅ База данных инициализирована")
    
    async def create_default_settings(self):
        """Создать дефолтные настройки системы"""
        async with self.async_session_maker() as session:
            from sqlalchemy import select
            
            # Проверяем существующие настройки
            query = select(SystemSettings)
            result = await session.execute(query)
            existing = result.scalars().all()
            
            if not existing:
                default_settings = [
                    SystemSettings(key="min_rub_amount", value=str(Config.MIN_RUB_AMOUNT), description="Минимальная сумма обмена в RUB"),
                    SystemSettings(key="max_rub_amount", value=str(Config.MAX_RUB_AMOUNT), description="Максимальная сумма обмена в RUB"),
                    SystemSettings(key="markup_rub", value=str(Config.DEFAULT_MARKUP_RUB), description="Наценка в рублях"),  # Уже правильно
                    SystemSettings(key="manager_chat_id", value=str(Config.MANAGER_CHAT_ID or ""), description="ID чата для уведомлений менеджеров"),
                    SystemSettings(key="approved_chat_id", value=str(Config.APPROVED_CHAT_ID or ""), description="ID чата для принятых заявок"),
                    SystemSettings(key="require_sms", value=str(Config.REQUIRE_SMS), description="Требовать SMS код"),
                ]
                
                for setting in default_settings:
                    session.add(setting)
                
                await session.commit()
                print("✅ Дефолтные настройки созданы")
    
    async def get_async_session(self) -> AsyncSession:
        """Получить асинхронную сессию"""
        if not self.async_session_maker:
            await self.init()
        async with self.async_session_maker() as session:
            yield session
    
    async def get_setting(self, key: str, default=None):
        """Получить настройку"""
        async with self.async_session_maker() as session:
            from sqlalchemy import select
            query = select(SystemSettings).where(SystemSettings.key == key)
            result = await session.execute(query)
            setting = result.scalar_one_or_none()
            
            if setting:
                return setting.value
            return default
    
    async def update_setting(self, key: str, value: str, description: str = None):
        """Обновить настройку"""
        async with self.async_session_maker() as session:
            from sqlalchemy import select
            query = select(SystemSettings).where(SystemSettings.key == key)
            result = await session.execute(query)
            setting = result.scalar_one_or_none()
            
            if setting:
                setting.value = value
                if description:
                    setting.description = description
            else:
                setting = SystemSettings(key=key, value=value, description=description)
                session.add(setting)
            
            await session.commit()