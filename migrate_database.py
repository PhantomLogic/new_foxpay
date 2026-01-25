import asyncio
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database import Database, ExchangeClaim, Base
from sqlalchemy import text

async def update_database():
    """Обновить структуру базы данных"""
    db = Database()
    await db.init()
    
    async with db.engine.begin() as conn:
        print("🔄 Проверяем структуру базы данных...")
        
        # Проверяем существующие колонки в таблице exchange_claims
        try:
            result = await conn.execute(text("""
                SELECT column_name FROM information_schema.columns 
                WHERE table_name = 'exchange_claims' AND column_name = 'admin_notification_sent'
            """))
            column_exists = result.fetchone() is not None
            
            if not column_exists:
                print("➕ Добавляем недостающие колонки в exchange_claims...")
                
                # Добавляем недостающие колонки
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN admin_notification_sent BOOLEAN DEFAULT FALSE
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN admin_notified_message_id BIGINT
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN manager_notification_sent BOOLEAN DEFAULT FALSE
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN manager_notified_message_id BIGINT
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN approved_chat_message_id BIGINT
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN rejected_by BIGINT
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN rejected_reason TEXT
                """))
                
                await conn.execute(text("""
                    ALTER TABLE exchange_claims 
                    ADD COLUMN rejected_at TIMESTAMP WITH TIME ZONE
                """))
                
                print("✅ Колонки добавлены успешно!")
            else:
                print("✅ Все колонки уже существуют")
                
        except Exception as e:
            print(f"⚠️ Ошибка при проверке структуры: {e}")
            
        # Проверяем существование таблицы daily_stats
        try:
            result = await conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'daily_stats'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("➕ Создаем таблицу daily_stats...")
                
                # Создаем таблицу daily_stats
                await conn.execute(text("""
                    CREATE TABLE daily_stats (
                        id SERIAL PRIMARY KEY,
                        date TIMESTAMP NOT NULL UNIQUE,
                        total_claims INTEGER DEFAULT 0,
                        completed_claims INTEGER DEFAULT 0,
                        rejected_claims INTEGER DEFAULT 0,
                        total_rub NUMERIC(15, 2) DEFAULT 0,
                        total_usdt NUMERIC(15, 8) DEFAULT 0,
                        total_profit_usdt NUMERIC(15, 8) DEFAULT 0,
                        total_profit_rub NUMERIC(15, 2) DEFAULT 0,
                        updated_at TIMESTAMP WITH TIME ZONE
                    )
                """))
                print("✅ Таблица daily_stats создана!")
            else:
                print("✅ Таблица daily_stats уже существует")
                
        except Exception as e:
            print(f"⚠️ Ошибка при создании daily_stats: {e}")
        
        # Проверяем существование таблицы auth_tokens
        try:
            result = await conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'auth_tokens'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("➕ Создаем таблицу auth_tokens...")
                
                # Создаем таблицу auth_tokens
                await conn.execute(text("""
                    CREATE TABLE auth_tokens (
                        id SERIAL PRIMARY KEY,
                        token VARCHAR(64) UNIQUE NOT NULL,
                        role VARCHAR(20) NOT NULL,
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                        created_by BIGINT,
                        is_active BOOLEAN DEFAULT TRUE,
                        expires_at TIMESTAMP WITH TIME ZONE,
                        user_id BIGINT
                    )
                """))
                print("✅ Таблица auth_tokens создана!")
            else:
                print("✅ Таблица auth_tokens уже существует")
                
        except Exception as e:
            print(f"⚠️ Ошибка при создании auth_tokens: {e}")
        
        # Проверяем существование таблицы system_settings
        try:
            result = await conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'system_settings'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("➕ Создаем таблицу system_settings...")
                
                # Создаем таблицу system_settings
                await conn.execute(text("""
                    CREATE TABLE system_settings (
                        id SERIAL PRIMARY KEY,
                        key VARCHAR(50) UNIQUE NOT NULL,
                        value VARCHAR(500) NOT NULL,
                        description TEXT,
                        updated_at TIMESTAMP WITH TIME ZONE
                    )
                """))
                print("✅ Таблица system_settings создана!")
                
                # Добавляем дефолтные настройки
                from config import Config
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('min_rub_amount', :min, 'Минимальная сумма обмена в RUB')
                """), {'min': str(Config.MIN_RUB_AMOUNT)})
                
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('max_rub_amount', :max, 'Максимальная сумма обмена в RUB')
                """), {'max': str(Config.MAX_RUB_AMOUNT)})
                
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('markup_rub', :markup, 'Наценка в рублях')
                """), {'markup': str(Config.DEFAULT_MARKUP_RUB)})
                
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('manager_chat_id', :chat, 'ID чата для менеджеров')
                """), {'chat': str(Config.MANAGER_CHAT_ID or '')})
                
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('approved_chat_id', :chat, 'ID чата для завершенных заявок')
                """), {'chat': str(Config.APPROVED_CHAT_ID or '')})
                
                await conn.execute(text("""
                    INSERT INTO system_settings (key, value, description) 
                    VALUES ('require_sms', :sms, 'Требовать SMS код')
                """), {'sms': str(Config.REQUIRE_SMS)})
                
                print("✅ Дефолтные настройки добавлены!")
            else:
                print("✅ Таблица system_settings уже существует")
                
        except Exception as e:
            print(f"⚠️ Ошибка при создании system_settings: {e}")
    
    print("✅ База данных обновлена!")
    await db.engine.dispose()

async def recreate_tables():
    """Пересоздать все таблицы (ОПАСНО - удалит все данные!)"""
    print("⚠️  ВНИМАНИЕ: Эта операция удалит все данные в базе!")
    confirm = input("Продолжить? (yes/no): ")
    
    if confirm.lower() != 'yes':
        print("❌ Отменено")
        return
    
    db = Database()
    await db.init()
    
    async with db.engine.begin() as conn:
        print("🗑️  Удаляем все таблицы...")
        
        # Удаляем таблицы в правильном порядке
        await conn.run_sync(Base.metadata.drop_all)
        
        print("🔄 Создаем таблицы заново...")
        # Создаем таблицы заново
        await conn.run_sync(Base.metadata.create_all)
    
    print("✅ Таблицы пересозданы!")
    await db.engine.dispose()

if __name__ == "__main__":
    print("🔄 Обновление базы данных...")
    print("1. Обновить структуру (без потери данных)")
    print("2. Пересоздать все таблицы (удалит все данные!)")
    
    choice = input("Выберите вариант (1/2): ")
    
    if choice == "1":
        asyncio.run(update_database())
    elif choice == "2":
        asyncio.run(recreate_tables())
    else:
        print("❌ Неверный выбор")