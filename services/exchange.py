from decimal import Decimal
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, func
from config import Config
from database import ExchangeClaim, ClaimStatus
from services.rate_service import RateService

class ExchangeService:
    @staticmethod
    def generate_claim_number(last_id: int) -> str:
        year = datetime.now().year
        month = datetime.now().month
        number = str(last_id + 1).zfill(4)
        return f"FOX-{year}{month:02d}-{number}"
    
    @staticmethod
    def calculate_usdt_amount(rub_amount: Decimal, display_rate: Decimal) -> Decimal:
        return rub_amount / display_rate
    
    @staticmethod
    async def create_claim(session, user_id: int, username: str, rub_amount: Decimal, client_bank: str = None) -> ExchangeClaim:
        rate_service = RateService()
        base_rate = await rate_service.get_current_base_rate()
        
        from database import Database
        db = Database()
        await db.init()
        
        # Получаем наценку в рублях
        markup_rub = Decimal(await db.get_setting("markup_rub", str(2.00)))  # Здесь используется 2.00, но лучше использовать Config.DEFAULT_MARKUP_RUB
        
        # Исправляем:
        markup_rub = Decimal(await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB)))
            
        # Курс для клиента = базовый курс + наценка в рублях
        display_rate = base_rate + markup_rub
        
        usdt_amount = ExchangeService.calculate_usdt_amount(rub_amount, display_rate)
        
        # Получаем последний ID безопасным способом
        try:
            query = select(func.max(ExchangeClaim.id))
            result = await session.execute(query)
            last_id = result.scalar() or 0
        except Exception as e:
            print(f"⚠️ Ошибка при получении последнего ID, используем 0: {e}")
            last_id = 0
        
        now = datetime.now(timezone.utc)
        
        claim = ExchangeClaim(
            claim_number=ExchangeService.generate_claim_number(last_id),
            rub_amount=rub_amount,
            usdt_amount=usdt_amount,
            display_rate=display_rate,
            base_rate=base_rate,
            markup=markup_rub,
            status=ClaimStatus.NEW,
            client_username=username,
            client_user_id=user_id,
            client_bank=client_bank,
            rate_locked_until=now + timedelta(minutes=30),
            expires_at=now + timedelta(minutes=30)
        )
        
        session.add(claim)
        await session.commit()
        await session.refresh(claim)
        
        print(f"✅ Заявка создана: #{claim.claim_number}")
        return claim
    
    @staticmethod
    async def update_claim_profit(session, claim_id: int):
        from sqlalchemy import select
        from decimal import Decimal, ROUND_HALF_UP
        
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.base_rate and claim.display_rate and claim.rub_amount:
            usdt_at_base_rate = claim.rub_amount / claim.base_rate
            usdt_at_display_rate = claim.rub_amount / claim.display_rate
            claim.profit_usdt = usdt_at_base_rate - usdt_at_display_rate
            
            current_base_rate = Decimal(str(await RateService().get_current_base_rate()))
            claim.profit_rub = claim.profit_usdt * current_base_rate
            
            claim.profit_usdt = claim.profit_usdt.quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
            claim.profit_rub = claim.profit_rub.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            await session.commit()
            print(f"✅ Прибыль заявки #{claim.claim_number}: {claim.profit_usdt} USDT, {claim.profit_rub} RUB")