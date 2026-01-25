from services.validation import Validator
from config import Config

class WalletService:
    
    @staticmethod
    async def format_payment_message(claim, wallet: str) -> str:
        usdt_amount = Validator.format_usdt(claim.usdt_amount)
        
        return (
            f"💸 <b>Отправить USDT</b>\n\n"
            f"Заявка: #{claim.claim_number}\n"
            f"Клиент: @{claim.client_username}\n"
            f"Сумма: <b>{usdt_amount} USDT</b>\n"
            f"Кошелек: <code>{wallet}</code>\n\n"
            f"📊 Базовый курс: {claim.base_rate:.2f} ₽\n"
            f"💰 Курс клиента: {claim.display_rate:.2f} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}"
        )
    
    @staticmethod
    async def get_bank_info(bank_key: str) -> str:
        """Получить информацию о банке"""
        banks_info = {
            "tinkoff": "💳 **Тинькофф**\nРеквизиты: ...",
            "sber": "💳 **Сбербанк**\nРеквизиты: ...",
            "vtb": "💳 **ВТБ**\nРеквизиты: ...",
            "alpha": "💳 **Альфа-Банк**\nРеквизиты: ...",
            "gazprom": "💳 **Газпромбанк**\nРеквизиты: ..."
        }
        
        return banks_info.get(bank_key, "Информация о банке отсутствует")
    
    @staticmethod
    async def validate_and_format_wallet(wallet: str) -> tuple[bool, str, str]:
        """Проверить и отформатировать кошелек"""
        from services.validation import Validator
        
        is_valid, error_msg = Validator.validate_trc20_wallet(wallet)
        if not is_valid:
            return False, error_msg, ""
        
        # Форматируем для отображения
        formatted = f"{wallet[:8]}...{wallet[-6:]}"
        return True, "", formatted