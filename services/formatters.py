def format_number(number):
    """Форматирование чисел с пробелами"""
    return f"{number:,}".replace(",", " ")

def format_datetime(dt):
    """Форматирование даты и времени"""
    return dt.strftime("%d.%m.%Y %H:%M")