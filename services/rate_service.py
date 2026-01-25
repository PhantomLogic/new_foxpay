import aiohttp
import asyncio
from decimal import Decimal
from datetime import datetime, timedelta
import logging
from config import Config
from database import Database

logger = logging.getLogger(__name__)

class RateService:
    _instance = None
    _current_rate = Decimal("90.0")
    _last_update = None
    _update_task = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(RateService, cls).__new__(cls)
        return cls._instance
    
    async def get_external_rate(self) -> Decimal:
        try:
            logger.info(f"Запрашиваем курс с API: {Config.RATE_API_URL}")
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.get(Config.RATE_API_URL) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        logger.info(f"Получены данные от API: {data}")
                        
                        if isinstance(data, dict):
                            if 'sell' in data:
                                rate_value = data['sell']
                                logger.info(f"Найден ключ 'sell': {rate_value}")
                                if isinstance(rate_value, (int, float, str)):
                                    rate = Decimal(str(rate_value))
                                    logger.info(f"Курс продажи: {rate} ₽")
                                    return rate
                            
                            elif 'rate' in data and isinstance(data['rate'], dict):
                                if 'sell' in data['rate']:
                                    rate_value = data['rate']['sell']
                                    logger.info(f"Найден ключ 'rate.sell': {rate_value}")
                                    return Decimal(str(rate_value))
                            
                            elif 'buy' in data and 'sell' in data:
                                buy = Decimal(str(data['buy']))
                                sell = Decimal(str(data['sell']))
                                logger.info(f"Найдены buy={buy}, sell={sell}")
                                return sell
                            
                            for key in ['price', 'value', 'usdt', 'current_rate', 'usdtrub']:
                                if key in data:
                                    rate_value = data[key]
                                    if isinstance(rate_value, (int, float, str)):
                                        logger.info(f"Найден ключ '{key}': {rate_value}")
                                        return Decimal(str(rate_value))
                            
                            if 'rate' in data and isinstance(data['rate'], (int, float, str)):
                                logger.info(f"Найден ключ 'rate' как число: {data['rate']}")
                                return Decimal(str(data['rate']))
                        elif isinstance(data, (int, float)):
                            logger.info(f"API вернул число: {data}")
                            return Decimal(str(data))
                        else:
                            text = await response.text()
                            logger.info(f"API вернул текст: {text}")
                            try:
                                return Decimal(text.strip())
                            except:
                                logger.error(f"Неверный формат ответа: {text}")
                        
                        logger.warning(f"Ключ 'sell' не найден в ответе API: {data}")
                        return None
                    else:
                        logger.error(f"Ошибка HTTP: {response.status}")
                        return None
        except Exception as e:
            logger.error(f"Ошибка получения курса: {e}")
            return None
    
    async def update_rate(self):
        external_rate = await self.get_external_rate()
        
        if external_rate:
            self._current_rate = external_rate
            self._last_update = datetime.now()
            logger.info(f"✅ Курс обновлен: {external_rate} ₽")
        else:
            if self._last_update is None:
                self._current_rate = Decimal("90.0")
                logger.warning(f"⚠️ Не удалось получить курс, используем дефолтный: {self._current_rate} ₽")
            else:
                logger.warning(f"⚠️ Не удалось обновить курс, используем предыдущий: {self._current_rate} ₽")
    
    async def get_current_base_rate(self) -> Decimal:
        if self._last_update is None or (datetime.now() - self._last_update) > timedelta(minutes=Config.RATE_CACHE_MINUTES):
            await self.update_rate()
        return self._current_rate
    
    async def get_display_rate(self) -> Decimal:
        base_rate = await self.get_current_base_rate()
        
        db = Database()
        await db.init()
        
        # Получаем наценку в рублях
        markup_rub = Decimal(await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB)))  # Уже правильно
        
        # Курс для клиента = базовый курс + наценка в рублях
        display_rate = base_rate + markup_rub
        
        logger.info(f"Базовый курс: {base_rate} ₽, наценка: {markup_rub} ₽, курс для клиентов: {display_rate} ₽")
        
        return display_rate
    
    async def get_current_rate(self) -> Decimal:
        return await self.get_display_rate()
    
    async def get_rate_with_markup(self) -> tuple[Decimal, Decimal]:
        """Получить оба курса: базовый и с наценкой"""
        base_rate = await self.get_current_base_rate()
        
        db = Database()
        await db.init()
        markup_rub = Decimal(await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB)))
        
        display_rate = base_rate + markup_rub
        return base_rate, display_rate
    
    async def start_background_update(self):
        await self.update_rate()
        
        while True:
            await asyncio.sleep(Config.RATE_CACHE_MINUTES * 60)
            await self.update_rate()
    
    def get_rate_info(self) -> dict:
        db = Database()
        
        async def get_info():
            await db.init()
            markup_rub = Decimal(await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB)))
            display_rate = self._current_rate + markup_rub
            
            return {
                "base_rate": float(self._current_rate),
                "display_rate": float(display_rate),
                "markup_rub": float(markup_rub),
                "last_update": self._last_update.strftime("%d.%m.%Y %H:%M:%S") if self._last_update else "Не обновлялся"
            }
        
        import asyncio
        return asyncio.run(get_info())
    
    async def get_rate_for_role(self, role: str) -> Decimal:
        if role == "client":
            return await self.get_display_rate()
        else:
            return await self.get_current_base_rate()