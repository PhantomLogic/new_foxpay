from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from config import Config

def get_main_menu(user_role):
    """Главное меню для всех ролей"""
    builder = InlineKeyboardBuilder()
    
    if user_role == Config.ROLE_CLIENT:
        builder.row(
            InlineKeyboardButton(text="💱 Начать обмен", callback_data="start_exchange"),
            InlineKeyboardButton(text="📋 Мои заявки", callback_data="my_claims")
        )
        builder.row(
            InlineKeyboardButton(text="📊 Текущий курс", callback_data="current_rate"),
            InlineKeyboardButton(text="ℹ️ Помощь", callback_data="help")
        )
    elif user_role == Config.ROLE_MANAGER:
        builder.row(
            InlineKeyboardButton(text="📋 Мои заявки", callback_data="manager_my_claims"),
            InlineKeyboardButton(text="📊 Статистика", callback_data="manager_stats")
        )
        builder.row(
            InlineKeyboardButton(text="📊 Курс обмена", callback_data="manager_rate"),
            InlineKeyboardButton(text="💬 Чат менеджеров", callback_data="manager_chat"),
        )
        builder.row(
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
        )
    elif user_role == Config.ROLE_ADMIN:
        builder.row(
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="admin_settings"),
            InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")
        )
        builder.row(
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_claims"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
        )
    
    return builder.as_markup()

def get_bank_selection_keyboard():
    builder = InlineKeyboardBuilder()
    
    for bank_key, bank_name in Config.AVAILABLE_BANKS.items():
        builder.row(
            InlineKeyboardButton(text=f"🏦 {bank_name}", callback_data=f"bank_{bank_key}")
        )
    
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="back"),
        InlineKeyboardButton(text="❌ Отменить", callback_data="cancel")
    )
    
    return builder.as_markup()

def get_admin_claim_actions_keyboard(claim_id: int):
    """Клавиатура для действий админа с новой заявкой"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Одобрить заявку", callback_data=f"admin_approve_{claim_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_reject_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Детали", callback_data=f"admin_details_{claim_id}"),
    )
    
    return builder.as_markup()

def get_admin_send_usdt_keyboard(claim_id: int):
    """Клавиатура для отправки USDT админом"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ USDT отправлены", callback_data=f"admin_complete_{claim_id}"),
        InlineKeyboardButton(text="📋 Детали", callback_data=f"admin_details_{claim_id}"),
    )
    
    return builder.as_markup()

def get_manager_actions_keyboard(claim_id: int):
    """Клавиатура для менеджера (проверка оплаты)"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Подтвердить оплату", callback_data=f"manager_approve_{claim_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"manager_reject_{claim_id}"),
    )
    
    return builder.as_markup()

def get_sms_verification_keyboard(claim_id: int):
    """Клавиатура для проверки SMS кода"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ SMS подтвержден", callback_data=f"sms_verified_{claim_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"manager_reject_{claim_id}"),
    )
    
    return builder.as_markup()

def get_admin_main_menu():
    """Главное меню админа"""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⚙️ Настройки", callback_data="admin_settings"),
        InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_claims"),
    )
    builder.row(
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
        InlineKeyboardButton(text="🔑 Токены", callback_data="tokens"),
    )
    builder.row(
        InlineKeyboardButton(text="🔄 Обновить курс", callback_data="refresh_rate"),
    )
    builder.row(
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    return builder.as_markup()

def get_cancel_keyboard(with_back=False):
    keyboard = []
    if with_back:
        keyboard.append([
            InlineKeyboardButton(text="◀️ Назад", callback_data="back"),
            InlineKeyboardButton(text="❌ Отменить", callback_data="cancel")
        ])
    else:
        keyboard.append([
            InlineKeyboardButton(text="❌ Отменить", callback_data="cancel")
        ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_back_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="◀️ Назад", callback_data="back")
        ]]
    )

def get_back_to_menu_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
        ]]
    )

def get_confirmation_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Подтвердить", callback_data="confirm_exchange"),
        InlineKeyboardButton(text="❌ Отменить", callback_data="cancel")
    )
    return builder.as_markup()

def get_tokens_menu():
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Создать токен менеджера", callback_data="create_manager_token"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Список токенов", callback_data="list_tokens"),
        InlineKeyboardButton(text="🔴 Деактивировать токен", callback_data="deactivate_token"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="back"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    return builder.as_markup()

def get_manager_claim_keyboard(claim_id: int):
    """Клавиатура для менеджера при работе с заявкой"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📱 Запросить SMS код", callback_data=f"req_sms_{claim_id}"),
        InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Детали заявки", callback_data=f"details_{claim_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="back"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    
    return builder.as_markup()

def get_sms_request_keyboard(claim_id: int):
    """Клавиатура после запроса SMS"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ SMS получен", callback_data=f"verify_sms_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim_id}"),
        InlineKeyboardButton(text="📋 Детали", callback_data=f"details_{claim_id}"),
    )
    
    return builder.as_markup()

def get_wallet_request_keyboard(claim_id: int):
    """Клавиатура после запроса кошелька"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Кошелек получен", callback_data=f"verify_wallet_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Детали", callback_data=f"details_{claim_id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="back"),
    )
    
    return builder.as_markup()

def get_manager_working_keyboard(claim_id: int):
    """Клавиатура для менеджера при работе с заявкой (после оплаты)"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="👁️ Посмотреть фото", callback_data=f"view_photo_{claim_id}"),
        InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="🔄 Обновить статус", callback_data=f"refresh_{claim_id}"),
    )
    
    return builder.as_markup()

def get_photo_view_keyboard(claim_id: int):
    """Клавиатура при просмотре фото оплаты"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Оплата верна", callback_data=f"payment_ok_{claim_id}"),
        InlineKeyboardButton(text="❌ Проблема с оплатой", callback_data=f"payment_problem_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data=f"refresh_{claim_id}"),
    )
    
    return builder.as_markup()

def get_problem_payment_keyboard(claim_id: int):
    """Клавиатура при проблеме с оплатой"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="❌ Неверная сумма", callback_data=f"problem_wrong_amount_{claim_id}"),
        InlineKeyboardButton(text="❌ Неверные реквизиты", callback_data=f"problem_wrong_details_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="❌ Нет подтверждения", callback_data=f"problem_no_proof_{claim_id}"),
        InlineKeyboardButton(text="❌ Другая проблема", callback_data=f"problem_other_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data=f"view_photo_{claim_id}"),
    )
    
    return builder.as_markup()

def get_sms_management_keyboard(claim_id: int):
    """Клавиатура для работы с SMS"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Ввести полученный SMS", callback_data=f"enter_sms_{claim_id}"),
        InlineKeyboardButton(text="🔄 Запросить повторно", callback_data=f"resend_sms_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data=f"refresh_{claim_id}"),
    )
    
    return builder.as_markup()

def get_wallet_management_keyboard(claim_id: int):
    """Клавиатура для работы с кошельком"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Кошелек получен", callback_data=f"verify_wallet_{claim_id}"),
        InlineKeyboardButton(text="💬 Напомнить клиенту", callback_data=f"remind_wallet_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Исправить кошелек", callback_data=f"edit_wallet_{claim_id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data=f"refresh_{claim_id}"),
    )
    
    return builder.as_markup()

def get_manager_accept_keyboard(claim_id: int):
    """Клавиатура для принятия заявки менеджером"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Принять заявку", callback_data=f"accept_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Детали заявки", callback_data=f"details_{claim_id}"),
    )
    
    return builder.as_markup()

def get_manager_chat_menu():
    """Меню для чата менеджеров"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📋 Мои заявки", callback_data="manager_my_claims"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="manager_stats"),
    )
    builder.row(
        InlineKeyboardButton(text="⚡ Быстрые команды", callback_data="manager_quick_cmds"),
    )
    
    return builder.as_markup()

def get_manager_quick_commands():
    """Быстрые команды для менеджера"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📋 /mclaims", callback_data="manager_my_claims"),
        InlineKeyboardButton(text="📊 /mstats", callback_data="manager_stats"),
    )
    builder.row(
        InlineKeyboardButton(text="🏠 /start", callback_data="main_menu"),
        InlineKeyboardButton(text="👨‍💼 /manager", callback_data="manager_menu"),
    )
    
    return builder.as_markup()

def get_sms_confirmation_keyboard(claim_id: int):
    """Клавиатура для подтверждения SMS кода"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Подтвердить SMS код", callback_data=f"verify_sms_{claim_id}"),
        InlineKeyboardButton(text="❌ Неверный код", callback_data=f"wrong_sms_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📱 Запросить новый SMS", callback_data=f"resend_sms_{claim_id}"),
    )
    
    return builder.as_markup()

# НОВЫЕ КНОПКИ ДЛЯ МЕНЕДЖЕРА

def get_manager_main_menu():
    """Главное меню для менеджера"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📋 Мои заявки", callback_data="manager_my_claims"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="manager_stats"),
    )
    builder.row(
        InlineKeyboardButton(text="📊 Курс обмена", callback_data="manager_rate"),
        InlineKeyboardButton(text="💬 Чат менеджеров", callback_data="manager_chat"),
    )
    builder.row(
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    
    return builder.as_markup()

def get_manager_menu():
    """Меню для команды /manager"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📊 Курс обмена", callback_data="manager_rate"),
        InlineKeyboardButton(text="📋 Мои заявки", callback_data="manager_my_claims"),
    )
    builder.row(
        InlineKeyboardButton(text="📊 Статистика", callback_data="manager_stats"),
        InlineKeyboardButton(text="⚡ Быстрые команды", callback_data="manager_quick_cmds"),
    )
    builder.row(
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    
    return builder.as_markup()

def get_manager_rate_keyboard():
    """Клавиатура для курса обмена менеджера"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="🔄 Обновить курс", callback_data="refresh_manager_rate"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Мои заявки", callback_data="manager_my_claims"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="manager_menu"),
    )
    
    return builder.as_markup()

def get_settings_menu():
    """Меню настроек для админа"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📊 Мин. сумма", callback_data="set_min_amount"),
        InlineKeyboardButton(text="📈 Макс. сумма", callback_data="set_max_amount"),
    )
    builder.row(
        InlineKeyboardButton(text="💰 Наценка (в ₽)", callback_data="set_markup"),
        InlineKeyboardButton(text="💬 Чат менеджеров", callback_data="set_manager_chat"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Чат завершенных", callback_data="set_approved_chat"),
        InlineKeyboardButton(text="📱 SMS код", callback_data="set_sms_required"),
    )
    builder.row(
        InlineKeyboardButton(text="🔑 Управление токенами", callback_data="tokens"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_menu"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    
    return builder.as_markup()

def get_stats_menu():
    """Меню статистики"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📅 Сегодня", callback_data="stats_today"),
        InlineKeyboardButton(text="📆 Вчера", callback_data="stats_yesterday"),
    )
    builder.row(
        InlineKeyboardButton(text="📈 За неделю", callback_data="stats_week"),
        InlineKeyboardButton(text="📊 За месяц", callback_data="stats_month"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Полная статистика", callback_data="stats_full"),
        InlineKeyboardButton(text="📅 По дате", callback_data="stats_by_date"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_settings")
    )
    
    return builder.as_markup()

def get_sms_required_keyboard():
    """Клавиатура для настройки SMS кода"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ Требовать SMS код", callback_data="sms_true"),
        InlineKeyboardButton(text="❌ Не требовать SMS код", callback_data="sms_false"),
    )
    builder.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_settings")
    )
    
    return builder.as_markup()

def get_claim_details_keyboard(claim_id: int, is_admin=False):
    """Клавиатура для деталей заявки"""
    builder = InlineKeyboardBuilder()
    
    if is_admin:
        builder.row(
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"admin_approve_{claim_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_reject_{claim_id}"),
        )
        builder.row(
            InlineKeyboardButton(text="🗑️ Удалить из чата", callback_data=f"admin_delete_{claim_id}"),
            InlineKeyboardButton(text="◀️ Назад", callback_data="admin_claims")
        )
    else:
        builder.row(
            InlineKeyboardButton(text="📸 Посмотреть фото", callback_data=f"view_photo_{claim_id}"),
            InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim_id}"),
        )
        builder.row(
            InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim_id}"),
        )
        builder.row(
            InlineKeyboardButton(text="◀️ Назад", callback_data="manager_my_claims")
        )
    
    return builder.as_markup()

def get_claim_completion_keyboard(claim_id: int):
    """Клавиатура для завершения заявки админом"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="✅ USDT отправлены", callback_data=f"admin_complete_{claim_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="📋 Детали", callback_data=f"admin_details_{claim_id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_claims"),
    )
    
    return builder.as_markup()