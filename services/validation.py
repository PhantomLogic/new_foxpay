import re
from decimal import Decimal
from config import Config

class Validator:
    @staticmethod
    def validate_rub_amount_with_limits(amount: str, min_amount: Decimal, max_amount: Decimal) -> tuple[bool, str]:
        try:
            amount_num = Decimal(amount.replace(",", "."))
            if amount_num < min_amount:
                return False, f"Минимальная сумма: {Validator.format_number(min_amount)} ₽"
            if amount_num > max_amount:
                return False, f"Максимальная сумма: {Validator.format_number(max_amount)} ₽"
            return True, ""
        except:
            return False, "Введите корректную сумму"
    
    @staticmethod
    def validate_rub_amount(amount: str) -> tuple[bool, str]:
        # Для обратной совместимости
        return Validator.validate_rub_amount_with_limits(
            amount, 
            Decimal(str(Config.MIN_RUB_AMOUNT)), 
            Decimal(str(Config.MAX_RUB_AMOUNT))
        )
    
    @staticmethod
    def validate_trc20_wallet(wallet: str) -> tuple[bool, str]:
        pattern = r'^T[A-Za-z0-9]{33}$'
        if re.match(pattern, wallet):
            return True, ""
        return False, "Неверный формат TRC20 кошелька. Должен начинаться с T и содержать 34 символа"
    
    @staticmethod
    def validate_sms_code(sms: str) -> tuple[bool, str]:
        pattern = r'^\d{4,6}$'
        if re.match(pattern, sms):
            return True, ""
        return False, "SMS код должен содержать 4-6 цифр"
    
    @staticmethod
    def format_number(number) -> str:
        if number is None:
            return "0"
        if isinstance(number, Decimal):
            number = float(number)
        return f"{number:,.2f}".replace(",", " ").replace(".00", "").replace(".", ",")
    
    @staticmethod
    def format_usdt(number) -> str:
        if number is None:
            return "0"
        if isinstance(number, Decimal):
            number = float(number)
        return f"{number:,.6f}".replace(",", " ").rstrip('0').rstrip('.')