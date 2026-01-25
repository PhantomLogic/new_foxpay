from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command
from sqlalchemy import select, func, and_
from decimal import Decimal
from datetime import date, datetime, timedelta, timezone
import secrets
import logging
import asyncio

# Импортируем только нужные классы
from database import Database, ExchangeClaim, ClaimStatus, AuthToken
from keyboards.inline import *  # ВАЖНО: звездочка импортирует все функции
from services.validation import Validator
from services.rate_service import RateService
from services.security import SecurityService
from services.notification import NotificationService
from config import Config

def get_utc_now():
    """Получить текущее время UTC с временной зоной"""
    return datetime.now(timezone.utc)

def make_aware(dt):
    """Сделать datetime aware (с временной зоной)"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

router = Router()
logger = logging.getLogger(__name__)

class AdminStates(StatesGroup):
    waiting_min_amount = State()
    waiting_max_amount = State()
    waiting_markup = State()
    waiting_manager_chat = State()
    waiting_approved_chat = State()
    waiting_token_delete = State()
    waiting_stats_date = State()
    waiting_reject_reason = State()
    waiting_sms_setting = State()
    waiting_token_expiry = State()
    waiting_set_min_amount = State()
    waiting_set_max_amount = State()
    waiting_set_markup = State()
    waiting_set_manager_chat = State()
    waiting_set_approved_chat = State()

# Глобальный словарь для блокировок заявок
claim_locks = {}

# Команда /admin
@router.message(Command("admin"))
async def admin_command(message: Message):
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "admin":
        await message.answer("❌ У вас нет доступа к админ-панели")
        return
    
    await message.answer(
        "👑 <b>Панель администратора</b>\n\n"
        "Выберите раздел:",
        reply_markup=get_admin_main_menu()
    )

# Главное меню админа
@router.callback_query(F.data == "admin_menu")
async def admin_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "👑 <b>Панель администратора</b>\n\n"
        "Выберите раздел:",
        reply_markup=get_admin_main_menu()
    )
    await callback.answer()

# Одобрение заявки админом (с блокировкой)
@router.callback_query(F.data.startswith("admin_approve_"))
async def admin_approve_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        # Проверяем статус заявки - должна быть NEW
        if claim.status != ClaimStatus.NEW:
            status_text = "Неизвестный статус"
            try:
                status_text = claim.status.value
            except:
                pass
                
            await callback.answer(
                f"⚠️ Заявка уже обработана. Текущий статус: {status_text}", 
                show_alert=True
            )
            return
        
        # Обновляем статус заявки
        claim.status = ClaimStatus.ADMIN_APPROVED
        claim.admin_id = callback.from_user.id
        await session.commit()
        
        # Уведомляем всех
        notification_service = NotificationService()
        
        # 1. Удаляем старое сообщение с кнопками
        if claim.admin_notified_message_id:
            try:
                await callback.bot.delete_message(
                    chat_id=callback.from_user.id,
                    message_id=claim.admin_notified_message_id
                )
            except Exception as e:
                print(f"⚠️ Не удалось удалить старое сообщение: {e}")
        
        # 2. Отправляем новое сообщение админу об успешном одобрении
        try:
            await callback.bot.send_message(
                chat_id=callback.from_user.id,
                text=f"✅ <b>ЗАЯВКА ОДОБРЕНА #{claim.claim_number}</b>\n\n"
                     f"👤 Клиент: @{claim.client_username}\n"
                     f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                     f"🪙 К получению: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                     f"🏦 Банк: {claim.client_bank or 'Не указан'}\n\n"
                     f"<b>Заявка отправлена менеджерам в личные сообщения.</b>\n\n"
                     f"<i>Ожидайте, когда менеджер примет заявку.</i>"
            )
        except Exception as e:
            print(f"❌ Ошибка отправки админу: {e}")
        
        # 3. Отправляем заявку менеджерам в ЛИЧНЫЕ СООБЩЕНИЯ
        await notification_service.notify_admin_approved_to_managers(claim, callback.bot)
        
        # 4. Просим клиента оплатить
        await notification_service.ask_for_payment(claim, callback.bot)
        
        # 5. Уведомляем клиента об одобрении заявки (упрощенный вариант)
        await callback.bot.send_message(
            chat_id=claim.client_user_id,
            text=f"✅ <b>Заявка одобрена!</b>\n\n"
                 f"Заявка <code>{claim.claim_number}</code> одобрена администратором.\n\n"
                 f"<b>Инструкция по оплате:</b>\n"
                 f"1. Оплатите {Validator.format_number(claim.rub_amount)} ₽ в банке {claim.client_bank}\n"
                 f"2. Сделайте скриншот успешной оплаты\n"
                 f"3. <b>Пришлите фото/скриншот операции в этот чат</b>\n\n"
                 f"После оплаты менеджер проверит вашу заявку."
        )
    
    await callback.answer("✅ Заявка одобрена и отправлена менеджерам")

# Завершение заявки админом (отправка USDT)
@router.callback_query(F.data.startswith("admin_complete_"))
async def admin_complete_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.status != ClaimStatus.AWAITING_USDT:
            await callback.answer("⚠️ Заявка не готова к завершению", show_alert=True)
            return
        
        claim.status = ClaimStatus.COMPLETED
        claim.completed_at = datetime.utcnow()
        claim.usdt_sent_at = datetime.utcnow()
        claim.confirmed_by = callback.from_user.id
        
        # Обновляем прибыль
        from services.exchange import ExchangeService
        await ExchangeService.update_claim_profit(session, claim.id)
        
        await session.commit()
        
        # Уведомляем всех с ФОТО
        notification_service = NotificationService()
        await notification_service.notify_claim_completed_with_photo(claim, callback.bot)
        
        # Удаляем сообщение у админа (если есть)
        if claim.admin_notified_message_id:
            try:
                await callback.bot.delete_message(
                    chat_id=callback.from_user.id,
                    message_id=claim.admin_notified_message_id
                )
            except:
                pass
    
    # Вместо edit_text используем send_message (избегаем ошибки)
    await callback.message.answer(
        f"✅ <b>USDT отправлены!</b>\n\n"
        f"Заявка <code>{claim.claim_number}</code> завершена.\n"
        f"✅ Клиент уведомлен.\n"
        f"✅ Менеджер уведомлен.\n"
        f"✅ Заявка отправлена в общий чат С ФОТО.",
        reply_markup=get_back_keyboard()
    )
    
    # Пытаемся удалить старое сообщение с кнопками
    try:
        await callback.message.delete()
    except:
        pass
        
    await callback.answer()
# Отклонение заявки админом
@router.callback_query(F.data.startswith("admin_reject_"))
async def admin_reject_claim_start(callback: CallbackQuery, state: FSMContext):
    claim_id = int(callback.data.split("_")[2])
    
    await state.update_data(claim_id=claim_id)
    
    await callback.message.answer(
        "❌ <b>Отклонение заявки</b>\n\n"
        "Введите причину отклонения заявки:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_reject_reason)

@router.message(AdminStates.waiting_reject_reason)
async def admin_reject_claim_process(message: Message, state: FSMContext):
    reason = message.text.strip()
    data = await state.get_data()
    claim_id = data.get("claim_id")
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        claim.status = ClaimStatus.REJECTED
        claim.admin_id = message.from_user.id
        claim.payment_comment = reason
        await session.commit()
        
        # Уведомляем клиента
        notification_service = NotificationService()
        await notification_service.notify_claim_rejected(claim, message.bot, reason)
        
        # Отправляем в чат принятых/отклоненных заявок
        await notification_service.send_to_approved_chat(
            claim,
            message.bot,
            f"❌ <b>ЗАЯВКА ОТКЛОНЕНА АДМИНОМ #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"👑 Отклонил админ: {message.from_user.id}\n"
            f"❌ Причина: {reason}"
        )
        
        # Удаляем сообщение у админа
        if claim.admin_notified_message_id:
            try:
                await message.bot.delete_message(
                    chat_id=message.from_user.id,
                    message_id=claim.admin_notified_message_id
                )
            except:
                pass
    
    await message.answer(
        f"✅ <b>Заявка отклонена</b>\n\n"
        f"Заявка <code>{claim.claim_number}</code> отклонена.\n"
        f"Клиент уведомлен.\n"
        f"Заявка перемещена в общий чат.",
        reply_markup=get_back_keyboard()
    )
    
    await state.clear()

# Завершение заявки админом (отправка USDT)
@router.callback_query(F.data.startswith("admin_complete_"))
async def admin_complete_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.status != ClaimStatus.AWAITING_USDT:
            await callback.answer("⚠️ Заявка не готова к завершению", show_alert=True)
            return
        
        claim.status = ClaimStatus.COMPLETED
        claim.completed_at = datetime.utcnow()
        claim.usdt_sent_at = datetime.utcnow()
        claim.confirmed_by = callback.from_user.id
        
        # Обновляем прибыль
        from services.exchange import ExchangeService
        await ExchangeService.update_claim_profit(session, claim.id)
        
        await session.commit()
        
        # Уведомляем всех с ФОТО
        notification_service = NotificationService()
        await notification_service.notify_claim_completed_with_photo(claim, callback.bot)
        
        # Удаляем сообщение у админа
        if claim.admin_notified_message_id:
            try:
                await callback.bot.delete_message(
                    chat_id=callback.from_user.id,
                    message_id=claim.admin_notified_message_id
                )
            except:
                pass
    
    await callback.message.edit_text(
        f"✅ <b>USDT отправлены!</b>\n\n"
        f"Заявка <code>{claim.claim_number}</code> завершена.\n"
        f"✅ Клиент уведомлен.\n"
        f"✅ Менеджер уведомлен.\n"
        f"✅ Заявка отправлена в общий чат С ФОТО.",
        reply_markup=get_back_keyboard()
    )
    await callback.answer()

# Детали заявки для админа
@router.callback_query(F.data.startswith("admin_details_"))
async def admin_show_claim_details(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        markup_percent = claim.markup * 100
        
        text = (
            f"📋 <b>ДЕТАЛИ ЗАЯВКИ #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"🆔 ID клиента: <code>{claim.client_user_id}</code>\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 К получению: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"📊 Базовый курс: {claim.base_rate:.2f} ₽\n"
            f"💰 Курс с наценкой ({markup_percent:.1f}%): {claim.display_rate:.2f} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"💼 Кошелек: {claim.client_wallet or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
        )
        
        if claim.expires_at:
            text += f"⏰ Истекает: {claim.expires_at.strftime('%d.%m.%Y %H:%M')}\n"
        
        if claim.admin_id:
            text += f"👑 Проверил админ: {claim.admin_id}\n"
        
        if claim.manager_id:
            text += f"👨‍💼 Обрабатывает менеджер: {claim.manager_id}\n"
        
        if claim.profit_usdt and claim.profit_usdt > 0:
            text += f"📈 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT ({Validator.format_number(claim.profit_rub)} ₽)\n"
        
        text += f"\n<b>Статус: {claim.status.value.upper()}</b>"
        
        if claim.payment_screenshot:
            text += f"\n\n📸 <i>Есть фото оплаты</i>"
        
        if claim.sms_code:
            text += f"\n📱 SMS код: {claim.sms_code}"
    
    keyboard = InlineKeyboardBuilder()
    
    if claim.status == ClaimStatus.NEW:
        keyboard.row(
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"admin_approve_{claim_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_reject_{claim_id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_USDT:
        keyboard.row(
            InlineKeyboardButton(text="✅ USDT отправлены", callback_data=f"admin_complete_{claim_id}"),
        )
    
    keyboard.row(
        InlineKeyboardButton(text="🗑️ Удалить из чата", callback_data=f"admin_delete_{claim_id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_claims")
    )
    
    await callback.message.edit_text(
        text,
        reply_markup=keyboard.as_markup()
    )
    await callback.answer()

# Удаление заявки из личного чата админа
@router.callback_query(F.data.startswith("admin_delete_"))
async def admin_delete_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        # Удаляем сообщение у админа
        if claim.admin_notified_message_id:
            try:
                await callback.bot.delete_message(
                    chat_id=callback.from_user.id,
                    message_id=claim.admin_notified_message_id
                )
            except:
                pass
    
    await callback.message.edit_text(
        f"🗑️ <b>Заявка удалена из вашего чата</b>\n\n"
        f"Заявка <code>{claim.claim_number}</code> удалена.\n"
        f"Она осталась в базе данных и общем чате.",
        reply_markup=get_back_keyboard()
    )
    await callback.answer()

# Все заявки
@router.callback_query(F.data == "admin_claims")
async def show_all_claims_admin(callback: CallbackQuery):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        # Получаем активные заявки у админа (новые и ожидающие USDT)
        query = select(ExchangeClaim).where(
            ExchangeClaim.admin_notification_sent == True,
            ExchangeClaim.status.in_([ClaimStatus.NEW, ClaimStatus.AWAITING_USDT])
        ).order_by(ExchangeClaim.created_at.desc()).limit(20)
        
        result = await session.execute(query)
        claims = result.scalars().all()
        
        total_query = select(func.count(ExchangeClaim.id))
        total_result = await session.execute(total_query)
        total_count = total_result.scalar() or 0
    
    if not claims:
        await callback.message.edit_text(
            "📋 <b>Ваши активные заявки</b>\n\n"
            "У вас нет активных заявок в чате.",
            reply_markup=get_back_keyboard()
        )
        return
    
    text = f"📋 <b>Ваши активные заявки</b> (всего в системе: {total_count})\n\n"
    
    for claim in claims:
        status_icons = {
            "new": "🆕",
            "awaiting_admin_review": "👑",
            "admin_approved": "✅",
            "awaiting_payment": "💳",
            "payment_uploaded": "📸",
            "awaiting_sms": "📱",
            "sms_verified": "✅",
            "awaiting_usdt": "💼",
            "rejected": "❌",
            "completed": "🎉",
            "expired": "⏰",
            "cancelled": "🚫"
        }
        
        status_icon = status_icons.get(claim.status.value, '📝')
        
        text += (
            f"{status_icon} <code>{claim.claim_number}</code>\n"
            f"👤 @{claim.client_username}\n"
            f"💵 {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🔄 {claim.status.value}\n"
            f"📅 {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
            f"⚡ /claim {claim.id}\n\n"
        )
    
    text += "<i>Для управления заявкой используйте команду /claim номер_заявки</i>"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard(),
        disable_web_page_preview=True
    )
    await callback.answer()

# Команда /claim для быстрого доступа
@router.message(Command("claim"))
async def handle_claim_command(message: Message):
    try:
        claim_id = int(message.text.split()[1])
    except (IndexError, ValueError):
        await message.answer(
            "❌ Неверный формат команды.\n\n"
            "Использование: <code>/claim номер_заявки</code>\n\n"
            "Пример: <code>/claim 1</code>"
        )
        return
    
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "admin":
        await message.answer("❌ У вас нет доступа к управлению заявками.")
        return
    
    await admin_show_claim_details_handler(message, claim_id)

async def admin_show_claim_details_handler(message: Message, claim_id: int):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        markup_percent = claim.markup * 100
        
        text = (
            f"📋 <b>ДЕТАЛИ ЗАЯВКИ #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"🆔 ID клиента: <code>{claim.client_user_id}</code>\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 К отправке: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"📊 Базовый курс: {claim.base_rate:.2f} ₽\n"
            f"💰 Курс с наценкой ({markup_percent:.1f}%): {claim.display_rate:.2f} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"💼 Кошелек: {claim.client_wallet or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
        )
        
        if claim.expires_at:
            text += f"⏰ Истекает: {claim.expires_at.strftime('%d.%m.%Y %H:%M')}\n"
        
        if claim.admin_id:
            text += f"👑 Проверил админ: {claim.admin_id}\n"
        
        if claim.manager_id:
            text += f"👨‍💼 Обрабатывает менеджер: {claim.manager_id}\n"
        
        if claim.profit_usdt and claim.profit_usdt > 0:
            text += f"📈 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT ({Validator.format_number(claim.profit_rub)} ₽)\n"
        
        text += f"\n<b>Статус: {claim.status.value.upper()}</b>"
        
        if claim.payment_screenshot:
            text += f"\n\n📸 <i>Есть фото оплаты</i>"
        
        if claim.sms_code:
            text += f"\n📱 SMS код: {claim.sms_code}"
    
    keyboard = InlineKeyboardBuilder()
    
    if claim.status == ClaimStatus.NEW:
        keyboard.row(
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"admin_approve_{claim_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_reject_{claim_id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_USDT:
        keyboard.row(
            InlineKeyboardButton(text="✅ USDT отправлены", callback_data=f"admin_complete_{claim_id}"),
        )
    
    keyboard.row(
        InlineKeyboardButton(text="🗑️ Удалить из чата", callback_data=f"admin_delete_{claim_id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_claims")
    )
    
    await message.answer(
        text,
        reply_markup=keyboard.as_markup()
    )

# Настройки системы
@router.callback_query(F.data == "admin_settings")
async def show_admin_settings(callback: CallbackQuery):
    from decimal import Decimal
    
    db = Database()
    await db.init()
    
    min_amount = await db.get_setting("min_rub_amount", str(Config.MIN_RUB_AMOUNT))
    max_amount = await db.get_setting("max_rub_amount", str(Config.MAX_RUB_AMOUNT))
    markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
    manager_chat = await db.get_setting("manager_chat_id", "Не указан")
    approved_chat = await db.get_setting("approved_chat_id", "Не указан")
    require_sms = await db.get_setting("require_sms", str(Config.REQUIRE_SMS))
    
    sms_status = "✅ Требуется" if require_sms == "True" else "❌ Не требуется"
    
    text = (
        "⚙️ <b>Настройки системы</b>\n\n"
        f"<b>Текущие настройки:</b>\n"
        f"• Минимальная сумма: {Validator.format_number(Decimal(min_amount))} ₽\n"
        f"• Максимальная сумма: {Validator.format_number(Decimal(max_amount))} ₽\n"
        f"• Наценка: {markup_rub} ₽\n"
        f"• Чат менеджеров: {manager_chat}\n"
        f"• Чат завершенных заявок: {approved_chat}\n"
        f"• SMS код: {sms_status}\n\n"
        f"<b>Выберите параметр для изменения:</b>"
    )
    
    # Клавиатура - меняем названия кнопок
    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(text="📊 Мин. сумма", callback_data="set_min_amount"),
        InlineKeyboardButton(text="📈 Макс. сумма", callback_data="set_max_amount"),
    )
    keyboard.row(
        InlineKeyboardButton(text="💰 Наценка (в ₽)", callback_data="set_markup"),  # Изменено
        InlineKeyboardButton(text="💬 Чат менеджеров", callback_data="set_manager_chat"),
    )
    keyboard.row(
        InlineKeyboardButton(text="📋 Чат завершенных", callback_data="set_approved_chat"),
        InlineKeyboardButton(text="📱 SMS код", callback_data="set_sms_required"),
    )
    keyboard.row(
        InlineKeyboardButton(text="🔑 Управление токенами", callback_data="tokens"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
    )
    keyboard.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_menu"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    
    await callback.message.edit_text(
        text,
        reply_markup=keyboard.as_markup()
    )

# Настройка минимальной суммы
@router.callback_query(F.data == "set_min_amount")
async def set_min_amount_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📊 <b>Установка минимальной суммы</b>\n\n"
        "Введите минимальную сумму обмена в рублях:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_set_min_amount)

@router.message(AdminStates.waiting_set_min_amount)
async def set_min_amount_process(message: Message, state: FSMContext):
    try:
        amount = Decimal(message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
        
        db = Database()
        await db.init()
        await db.update_setting("min_rub_amount", str(amount), "Минимальная сумма обмена в RUB")
        
        await message.answer(
            f"✅ Минимальная сумма установлена: {Validator.format_number(amount)} ₽",
            reply_markup=get_back_keyboard()
        )
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат суммы. Введите число больше 0:",
            reply_markup=get_back_keyboard()
        )

# Настройка максимальной суммы
@router.callback_query(F.data == "set_max_amount")
async def set_max_amount_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📈 <b>Установка максимальной суммы</b>\n\n"
        "Введите максимальную сумму обмена в рублях:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_set_max_amount)

@router.message(AdminStates.waiting_set_max_amount)
async def set_max_amount_process(message: Message, state: FSMContext):
    try:
        amount = Decimal(message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
        
        db = Database()
        await db.init()
        await db.update_setting("max_rub_amount", str(amount), "Максимальная сумма обмена в RUB")
        
        await message.answer(
            f"✅ Максимальная сумма установлена: {Validator.format_number(amount)} ₽",
            reply_markup=get_back_keyboard()
        )
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат суммы. Введите число больше 0:",
            reply_markup=get_back_keyboard()
        )

# Настройка наценки
@router.callback_query(F.data == "set_markup")
async def set_markup_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "💰 <b>Установка наценки</b>\n\n"
        "Введите наценку в рублях (например: 2.5):\n"
        "<i>Эта сумма добавится к базовому курсу для клиентов</i>",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_set_markup)

@router.message(AdminStates.waiting_set_markup)
async def set_markup_process(message: Message, state: FSMContext):
    try:
        markup = Decimal(message.text.replace(",", "."))
        if markup <= 0 or markup > 100:
            raise ValueError
        
        db = Database()
        await db.init()
        await db.update_setting("markup_rub", str(markup), "Наценка в рублях")
        
        await message.answer(
            f"✅ Наценка установлена: {markup} ₽\n\n"
            f"<i>Теперь курс для клиентов = базовый курс + {markup} ₽</i>",
            reply_markup=get_back_keyboard()
        )
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат. Введите число от 0.1 до 100:",
            reply_markup=get_back_keyboard()
        )

# Настройка чата менеджеров
@router.callback_query(F.data == "set_manager_chat")
async def set_manager_chat_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "💬 <b>Установка чата менеджеров</b>\n\n"
        "Введите ID чата для менеджеров:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_set_manager_chat)

@router.message(AdminStates.waiting_set_manager_chat)
async def set_manager_chat_process(message: Message, state: FSMContext):
    try:
        chat_id = int(message.text.strip())
        
        db = Database()
        await db.init()
        await db.update_setting("manager_chat_id", str(chat_id), "ID чата для менеджеров")
        
        await message.answer(
            f"✅ Чат менеджеров установлен: {chat_id}",
            reply_markup=get_back_keyboard()
        )
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат ID. Введите числовой ID чата:",
            reply_markup=get_back_keyboard()
        )

# Настройка чата завершенных заявок
@router.callback_query(F.data == "set_approved_chat")
async def set_approved_chat_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📋 <b>Установка чата завершенных заявок</b>\n\n"
        "Введите ID чата для завершенных заявок:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_set_approved_chat)

@router.message(AdminStates.waiting_set_approved_chat)
async def set_approved_chat_process(message: Message, state: FSMContext):
    try:
        chat_id = int(message.text.strip())
        
        db = Database()
        await db.init()
        await db.update_setting("approved_chat_id", str(chat_id), "ID чата для завершенных заявок")
        
        await message.answer(
            f"✅ Чат завершенных заявок установлен: {chat_id}",
            reply_markup=get_back_keyboard()
        )
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат ID. Введите числовой ID чата:",
            reply_markup=get_back_keyboard()
        )

# Настройка SMS кода
@router.callback_query(F.data == "set_sms_required")
async def set_sms_required_start(callback: CallbackQuery):
    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(text="✅ Требовать SMS код", callback_data="sms_true"),
        InlineKeyboardButton(text="❌ Не требовать SMS код", callback_data="sms_false"),
    )
    keyboard.row(
        InlineKeyboardButton(text="◀️ Назад", callback_data="admin_settings")
    )
    
    await callback.message.edit_text(
        "📱 <b>Настройка SMS кода</b>\n\n"
        "Требовать ли SMS код от клиента для подтверждения оплаты?",
        reply_markup=keyboard.as_markup()
    )

@router.callback_query(F.data == "sms_true")
async def set_sms_true(callback: CallbackQuery):
    db = Database()
    await db.init()
    await db.update_setting("require_sms", "True", "Требовать SMS код")
    
    await callback.answer("✅ SMS код теперь требуется", show_alert=True)
    await show_admin_settings(callback)

@router.callback_query(F.data == "sms_false")
async def set_sms_false(callback: CallbackQuery):
    db = Database()
    await db.init()
    await db.update_setting("require_sms", "False", "Требовать SMS код")
    
    await callback.answer("✅ SMS код теперь не требуется", show_alert=True)
    await show_admin_settings(callback)

# Управление токенами менеджеров
@router.callback_query(F.data == "tokens")
async def show_tokens_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🔑 <b>Управление токенами менеджеров</b>\n\n"
        "Выберите действие:",
        reply_markup=get_tokens_menu()
    )

@router.callback_query(F.data == "create_manager_token")
async def create_manager_token(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "⏳ <b>Создание токена менеджера</b>\n\n"
        "Введите срок действия токена в днях (например: 30):\n\n"
        "Или введите 0 для бессрочного токена:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_token_expiry)

@router.message(AdminStates.waiting_token_expiry)
async def create_token_with_expiry(message: Message, state: FSMContext):
    try:
        days = int(message.text.strip())
        if days < 0:
            raise ValueError
        
        db = Database()
        await db.init()
        
        async with db.async_session_maker() as session:
            token = secrets.token_hex(16)
            
            auth_token = AuthToken(
                token=token,
                role="manager",
                created_by=message.from_user.id,
                is_active=True
            )
            
            if days > 0:
                # Используем offset-aware datetime для PostgreSQL
                from datetime import timezone
                auth_token.expires_at = datetime.now(timezone.utc) + timedelta(days=days)
            
            session.add(auth_token)
            await session.commit()
            
            expiry_text = f"Срок действия: {days} дней" if days > 0 else "Бессрочный"
            
            await message.answer(
                f"✅ <b>Токен менеджера создан!</b>\n\n"
                f"Токен: <code>{token}</code>\n"
                f"{expiry_text}\n\n"
                f"<b>Отправьте этот токен менеджеру. Он должен использовать команду:</b>\n"
                f"<code>/auth {token}</code>\n\n"
                f"⚠️ <b>Внимание:</b> Сохраните токен, он показывается только один раз!\n"
                f"Токен можно активировать только один раз.",
                reply_markup=get_back_keyboard()
            )
        
        await state.clear()
    except:
        await message.answer(
            "❌ Неверный формат. Введите число дней (0 для бессрочного):",
            reply_markup=get_back_keyboard()
        )

@router.callback_query(F.data == "list_tokens")
async def list_tokens(callback: CallbackQuery):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(AuthToken).order_by(AuthToken.created_at.desc())
        result = await session.execute(query)
        tokens = result.scalars().all()
    
    if not tokens:
        await callback.message.edit_text(
            "📋 <b>Все токены</b>\n\n"
            "Нет созданных токенов.",
            reply_markup=get_back_keyboard()
        )
        return
    
    active_tokens = []
    expired_tokens = []
    inactive_tokens = []
    
    # Используем UTC время для сравнения
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # Делаем offset-naive
    
    for token in tokens:
        if not token.is_active:
            inactive_tokens.append(token)
        elif token.expires_at:
            # Приводим обе даты к offset-naive для сравнения
            expires_at_naive = token.expires_at.replace(tzinfo=None) if token.expires_at.tzinfo else token.expires_at
            if expires_at_naive < now:
                expired_tokens.append(token)
            else:
                active_tokens.append(token)
        else:
            # Токен без срока действия
            active_tokens.append(token)
    
    text = "📋 <b>Все токены</b>\n\n"
    
    if active_tokens:
        text += f"<b>✅ Активные ({len(active_tokens)}):</b>\n"
        for token in active_tokens:
            if token.expires_at:
                # Форматируем дату с учетом часового пояса
                expires_at_naive = token.expires_at.replace(tzinfo=None) if token.expires_at.tzinfo else token.expires_at
                expiry = f"до {expires_at_naive.strftime('%d.%m.%Y')}"
            else:
                expiry = "Бессрочный"
            activated = f"👤 ID {token.user_id}" if token.user_id else "❌ Не активирован"
            text += (
                f"• <code>{token.token[:8]}...</code>\n"
                f"  🟢 Активен | {activated}\n"
                f"  {expiry}\n"
                f"  📅 Создан: {token.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            )
    
    if expired_tokens:
        text += f"<b>⏰ Просроченные ({len(expired_tokens)}):</b>\n"
        for token in expired_tokens:
            expires_at_naive = token.expires_at.replace(tzinfo=None) if token.expires_at.tzinfo else token.expires_at
            activated = f"👤 ID {token.user_id}" if token.user_id else "❌ Не активирован"
            text += (
                f"• <code>{token.token[:8]}...</code>\n"
                f"  ⏰ Истек | {activated}\n"
                f"  📅 Истек: {expires_at_naive.strftime('%d.%m.%Y %H:%M')}\n\n"
            )
    
    if inactive_tokens:
        text += f"<b>🔴 Неактивные ({len(inactive_tokens)}):</b>\n"
        for token in inactive_tokens:
            activated = f"👤 ID {token.user_id}" if token.user_id else "❌ Не активирован"
            text += (
                f"• <code>{token.token[:8]}...</code>\n"
                f"  🔴 Деактивирован | {activated}\n"
                f"  📅 Создан: {token.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            )
    
    text += f"<b>Итого:</b> {len(tokens)} токенов\n"
    text += f"• 🟢 Активных: {len(active_tokens)}\n"
    text += f"• ⏰ Просроченных: {len(expired_tokens)}\n"
    text += f"• 🔴 Неактивных: {len(inactive_tokens)}"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard()
    )

@router.callback_query(F.data == "deactivate_token")
async def deactivate_token_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "🔴 <b>Деактивация токена</b>\n\n"
        "Введите токен для деактивации (первые 8 символов достаточно):",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_token_delete)

@router.message(AdminStates.waiting_token_delete)
async def deactivate_token_process(message: Message, state: FSMContext):
    token_part = message.text.strip()
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(AuthToken).where(AuthToken.token.like(f"{token_part}%"))
        result = await session.execute(query)
        token = result.scalar_one_or_none()
        
        if not token:
            await message.answer(
                "❌ Токен не найден.\n\n"
                "Попробуйте ввести первые 8 символов токена еще раз:",
                reply_markup=get_back_keyboard()
            )
            return
        
        token.is_active = False
        await session.commit()
        
        if token.expires_at:
            # Приводим к offset-naive для форматирования
            expires_at_naive = token.expires_at.replace(tzinfo=None) if token.expires_at.tzinfo else token.expires_at
            expiry = f"до {expires_at_naive.strftime('%d.%m.%Y')}"
        else:
            expiry = "Бессрочный"
            
        activated = 'Да (ID: ' + str(token.user_id) + ')' if token.user_id else 'Нет'
        
        await message.answer(
            f"✅ Токен успешно деактивирован!\n\n"
            f"Токен: <code>{token.token[:8]}...</code>\n"
            f"Роль: {token.role}\n"
            f"Срок: {expiry}\n"
            f"Создан: {token.created_at.strftime('%d.%m.%Y')}\n"
            f"Активирован: {activated}",
            reply_markup=get_back_keyboard()
        )
    
    await state.clear()

# Статистика системы
@router.callback_query(F.data == "admin_stats")
async def show_admin_stats(callback: CallbackQuery):
    await callback.message.answer(
        "📊 <b>Статистика системы</b>\n\n"
        "Выберите период для отчета:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📅 Сегодня", callback_data="stats_today")],
            [InlineKeyboardButton(text="📆 Вчера", callback_data="stats_yesterday")],
            [InlineKeyboardButton(text="📈 За неделю", callback_data="stats_week")],
            [InlineKeyboardButton(text="📊 За месяц", callback_data="stats_month")],
            [InlineKeyboardButton(text="📋 Полная статистика", callback_data="stats_full")],
            [InlineKeyboardButton(text="📅 По дате", callback_data="stats_by_date")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="admin_settings")]
        ])
    )
    await callback.answer()

@router.callback_query(F.data == "stats_today")
async def stats_today(callback: CallbackQuery):
    await show_date_stats(callback, datetime.now().date())
    await callback.answer()

@router.callback_query(F.data == "stats_yesterday")
async def stats_yesterday(callback: CallbackQuery):
    yesterday = (datetime.now() - timedelta(days=1)).date()
    await show_date_stats(callback, yesterday)
    await callback.answer()

@router.callback_query(F.data == "stats_week")
async def stats_week(callback: CallbackQuery):
    await show_period_stats(callback, 7, "за неделю")
    await callback.answer()

@router.callback_query(F.data == "stats_month")
async def stats_month(callback: CallbackQuery):
    await show_period_stats(callback, 30, "за месяц")
    await callback.answer()

@router.callback_query(F.data == "stats_full")
async def stats_full(callback: CallbackQuery):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        # Общая статистика
        total_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount),
            func.sum(ExchangeClaim.profit_usdt),
            func.sum(ExchangeClaim.profit_rub)
        )
        total_result = await session.execute(total_query)
        total_count, total_rub, total_usdt, total_profit_usdt, total_profit_rub = total_result.fetchone()
        
        # По статусам
        status_query = select(
            ExchangeClaim.status,
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount)
        ).group_by(ExchangeClaim.status)
        status_result = await session.execute(status_query)
        status_stats = status_result.fetchall()
        
        # По менеджерам
        managers_query = select(
            ExchangeClaim.manager_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount'),
            func.sum(ExchangeClaim.profit_rub).label('profit')
        ).where(
            ExchangeClaim.manager_id.isnot(None)
        ).group_by(ExchangeClaim.manager_id).order_by(func.sum(ExchangeClaim.profit_rub).desc())
        
        managers_result = await session.execute(managers_query)
        top_managers = []
        for manager_id, count, amount, profit in managers_result:
            if manager_id:
                top_managers.append({
                    "manager_id": manager_id,
                    "count": count or 0,
                    "amount": amount or Decimal('0'),
                    "profit": profit or Decimal('0')
                })
        
        # По админам
        admins_query = select(
            ExchangeClaim.admin_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount')
        ).where(
            ExchangeClaim.admin_id.isnot(None)
        ).group_by(ExchangeClaim.admin_id).order_by(func.count(ExchangeClaim.id).desc())
        
        admins_result = await session.execute(admins_query)
        top_admins = []
        for admin_id, count, amount in admins_result:
            if admin_id:
                top_admins.append({
                    "admin_id": admin_id,
                    "count": count or 0,
                    "amount": amount or Decimal('0')
                })
        
        # Последние 10 завершенных заявок
        recent_query = select(ExchangeClaim).where(
            ExchangeClaim.status == ClaimStatus.COMPLETED
        ).order_by(ExchangeClaim.completed_at.desc()).limit(10)
        
        recent_result = await session.execute(recent_query)
        recent_claims = recent_result.scalars().all()
        
        # Текущий курс
        from services.rate_service import RateService
        rate_service = RateService()
        current_base_rate = await rate_service.get_current_base_rate()
        current_display_rate = await rate_service.get_display_rate()
    
    text = (
        "📊 <b>ПОЛНАЯ СТАТИСТИКА СИСТЕМЫ</b>\n\n"
        
        f"<b>Общая статистика:</b>\n"
        f"• Всего заявок: <b>{total_count or 0}</b>\n"
        f"• Общий оборот: <b>{Validator.format_number(total_rub or Decimal('0'))} ₽</b>\n"
        f"• Обменяно USDT: <b>{Validator.format_number(total_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в USDT: <b>{Validator.format_number(total_profit_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в RUB: <b>{Validator.format_number(total_profit_rub or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>Текущие курсы:</b>\n"
        f"• Базовый курс: {current_base_rate:.2f} ₽\n"
        f"• Курс с наценкой: {current_display_rate:.2f} ₽\n"
        f"• Разница: {current_display_rate - current_base_rate:.2f} ₽\n\n"
        
        f"<b>По статусам:</b>\n"
    )
    
    for status, count, amount in status_stats:
        if count > 0:
            status_names = {
                "new": "🆕 Новые",
                "awaiting_admin_review": "👑 На проверке",
                "admin_approved": "✅ Одобрены",
                "awaiting_payment": "💳 Ожидают оплаты",
                "payment_uploaded": "📸 Фото отправлено",
                "awaiting_sms": "📱 Ожидают SMS",
                "sms_verified": "✅ SMS проверен",
                "awaiting_usdt": "💼 Ожидают кошелек",
                "rejected": "❌ Отклонены",
                "completed": "✅ Завершены",
                "expired": "⏰ Истекли",
                "cancelled": "🚫 Отменены"
            }
            
            status_text = status_names.get(status.value, status.value)
            text += f"• {status_text}: {count} ({Validator.format_number(amount or Decimal('0'))} ₽)\n"
    
    if top_managers:
        text += f"\n<b>Топ менеджеров по прибыли:</b>\n"
        for i, manager in enumerate(top_managers[:5], 1):
            text += (
                f"{i}. ID {manager['manager_id']}:\n"
                f"   📋 {manager['count']} заявок\n"
                f"   💵 {Validator.format_number(manager['amount'])} ₽\n"
                f"   📈 Прибыль: {Validator.format_number(manager['profit'])} ₽\n\n"
            )
    
    if top_admins:
        text += f"\n<b>Топ админов по проверке:</b>\n"
        for i, admin in enumerate(top_admins, 1):
            text += f"{i}. ID {admin['admin_id']}: {admin['count']} заявок проверено\n"
    
    if recent_claims:
        text += f"\n<b>Последние завершенные заявки:</b>\n"
        for i, claim in enumerate(recent_claims[:5], 1):
            text += (
                f"{i}. <code>{claim.claim_number}</code>\n"
                f"   💵 {Validator.format_number(claim.rub_amount)} ₽\n"
                f"   🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                f"   📈 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT\n"
                f"   📅 {claim.completed_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            )
    
    text += f"\n<i>Статистика обновлена: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard()
    )

@router.callback_query(F.data == "stats_by_date")
async def stats_by_date_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📅 <b>Статистика по дате</b>\n\n"
        "Введите дату в формате ДД.ММ.ГГГГ:\n"
        "Например: 15.01.2024",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(AdminStates.waiting_stats_date)

@router.message(AdminStates.waiting_stats_date)
async def stats_by_date_process(message: Message, state: FSMContext):
    date_input = message.text.strip()
    
    try:
        target_date = datetime.strptime(date_input, "%d.%m.%Y").date()
        await show_date_stats_message(message, target_date)
        await state.clear()
    except ValueError:
        await message.answer(
            "❌ Неверный формат даты.\n"
            "Введите дату в формате ДД.ММ.ГГГГ:\n"
            "Например: 15.01.2024",
            reply_markup=get_back_keyboard()
        )

async def show_date_stats(callback: CallbackQuery, target_date: date):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        start_date = datetime.combine(target_date, datetime.min.time())
        end_date = datetime.combine(target_date, datetime.max.time())
        
        # Статистика за день
        stats_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount),
            func.sum(ExchangeClaim.profit_usdt),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        )
        stats_result = await session.execute(stats_query)
        total_count, total_rub, total_usdt, total_profit_usdt, total_profit_rub = stats_result.fetchone()
        
        # По статусам
        status_query = select(
            ExchangeClaim.status,
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        ).group_by(ExchangeClaim.status)
        status_result = await session.execute(status_query)
        status_stats = status_result.fetchall()
        
        # Завершенные заявки за день
        completed_query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.status == ClaimStatus.COMPLETED
            )
        ).order_by(ExchangeClaim.completed_at.desc()).limit(10)
        
        completed_result = await session.execute(completed_query)
        completed_claims = completed_result.scalars().all()
    
    text = (
        f"📊 <b>СТАТИСТИКА ЗА {target_date.strftime('%d.%m.%Y')}</b>\n\n"
        
        f"<b>Основные показатели:</b>\n"
        f"• Всего заявок: <b>{total_count or 0}</b>\n"
        f"• Общий оборот: <b>{Validator.format_number(total_rub or Decimal('0'))} ₽</b>\n"
        f"• Обменяно USDT: <b>{Validator.format_number(total_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в USDT: <b>{Validator.format_number(total_profit_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в RUB: <b>{Validator.format_number(total_profit_rub or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>По статусам:</b>\n"
    )
    
    for status, count, amount in status_stats:
        if count > 0:
            status_names = {
                "new": "🆕 Новые",
                "awaiting_admin_review": "👑 На проверке",
                "admin_approved": "✅ Одобрены",
                "awaiting_payment": "💳 Ожидают оплаты",
                "payment_uploaded": "📸 Фото отправлено",
                "awaiting_sms": "📱 Ожидают SMS",
                "sms_verified": "✅ SMS проверен",
                "awaiting_usdt": "💼 Ожидают кошелек",
                "rejected": "❌ Отклонены",
                "completed": "✅ Завершены",
                "expired": "⏰ Истекли",
                "cancelled": "🚫 Отменены"
            }
            
            status_text = status_names.get(status.value, status.value)
            text += f"• {status_text}: {count} ({Validator.format_number(amount or Decimal('0'))} ₽)\n"
    
    if completed_claims:
        text += f"\n<b>Завершенные заявки за день:</b>\n"
        for i, claim in enumerate(completed_claims[:5], 1):
            text += (
                f"{i}. <code>{claim.claim_number}</code>\n"
                f"   💵 {Validator.format_number(claim.rub_amount)} ₽\n"
                f"   🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                f"   📈 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT\n\n"
            )
    
    text += f"\n<i>Отчет сгенерирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard()
    )

async def show_date_stats_message(message: Message, target_date: date):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        start_date = datetime.combine(target_date, datetime.min.time())
        end_date = datetime.combine(target_date, datetime.max.time())
        
        # Статистика за день
        stats_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount),
            func.sum(ExchangeClaim.profit_usdt),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        )
        stats_result = await session.execute(stats_query)
        total_count, total_rub, total_usdt, total_profit_usdt, total_profit_rub = stats_result.fetchone()
        
        # По статусам
        status_query = select(
            ExchangeClaim.status,
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        ).group_by(ExchangeClaim.status)
        status_result = await session.execute(status_query)
        status_stats = status_result.fetchall()
    
    text = (
        f"📊 <b>СТАТИСТИКА ЗА {target_date.strftime('%d.%m.%Y')}</b>\n\n"
        
        f"<b>Основные показатели:</b>\n"
        f"• Всего заявок: <b>{total_count or 0}</b>\n"
        f"• Общий оборот: <b>{Validator.format_number(total_rub or Decimal('0'))} ₽</b>\n"
        f"• Обменяно USDT: <b>{Validator.format_number(total_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в USDT: <b>{Validator.format_number(total_profit_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в RUB: <b>{Validator.format_number(total_profit_rub or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>По статусам:</b>\n"
    )
    
    for status, count, amount in status_stats:
        if count > 0:
            status_names = {
                "new": "🆕 Новые",
                "awaiting_admin_review": "👑 На проверке",
                "admin_approved": "✅ Одобрены",
                "awaiting_payment": "💳 Ожидают оплаты",
                "payment_uploaded": "📸 Фото отправлено",
                "awaiting_sms": "📱 Ожидают SMS",
                "sms_verified": "✅ SMS проверен",
                "awaiting_usdt": "💼 Ожидают кошелек",
                "rejected": "❌ Отклонены",
                "completed": "✅ Завершены",
                "expired": "⏰ Истекли",
                "cancelled": "🚫 Отменены"
            }
            
            status_text = status_names.get(status.value, status.value)
            text += f"• {status_text}: {count} ({Validator.format_number(amount or Decimal('0'))} ₽)\n"
    
    text += f"\n<i>Отчет сгенерирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    
    await message.answer(
        text,
        reply_markup=get_back_keyboard()
    )

async def show_period_stats(callback: CallbackQuery, days: int, period_name: str):
    db = Database()
    await db.init()
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    async with db.async_session_maker() as session:
        # Статистика за период
        stats_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount),
            func.sum(ExchangeClaim.profit_usdt),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            ExchangeClaim.created_at >= start_date
        )
        stats_result = await session.execute(stats_query)
        total_count, total_rub, total_usdt, total_profit_usdt, total_profit_rub = stats_result.fetchone()
        
        # По дням
        daily_stats = []
        for i in range(days):
            day_date = (end_date - timedelta(days=i)).date()
            day_start = datetime.combine(day_date, datetime.min.time())
            day_end = datetime.combine(day_date, datetime.max.time())
            
            day_query = select(
                func.count(ExchangeClaim.id),
                func.sum(ExchangeClaim.rub_amount),
                func.sum(ExchangeClaim.profit_rub)
            ).where(
                and_(
                    ExchangeClaim.created_at >= day_start,
                    ExchangeClaim.created_at <= day_end
                )
            )
            day_result = await session.execute(day_query)
            day_count, day_amount, day_profit = day_result.fetchone()
            
            daily_stats.append({
                "date": day_date,
                "count": day_count or 0,
                "amount": day_amount or Decimal('0'),
                "profit": day_profit or Decimal('0')
            })
    
    text = (
        f"📈 <b>СТАТИСТИКА {period_name.upper()}</b>\n"
        f"<i>{start_date.strftime('%d.%m.%Y')} - {end_date.strftime('%d.%m.%Y')}</i>\n\n"
        
        f"<b>Основные показатели:</b>\n"
        f"• Всего заявок: <b>{total_count or 0}</b>\n"
        f"• Общий оборот: <b>{Validator.format_number(total_rub or Decimal('0'))} ₽</b>\n"
        f"• Обменяно USDT: <b>{Validator.format_number(total_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в USDT: <b>{Validator.format_number(total_profit_usdt or Decimal('0'))}</b>\n"
        f"• Прибыль в RUB: <b>{Validator.format_number(total_profit_rub or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>По дням:</b>\n"
    )
    
    for day in daily_stats[:10]:  # Показываем последние 10 дней
        if day['count'] > 0:
            text += (
                f"• {day['date'].strftime('%d.%m')}: "
                f"{day['count']} заявок, "
                f"{Validator.format_number(day['amount'])} ₽, "
                f"прибыль {Validator.format_number(day['profit'])} ₽\n"
            )
    
    text += f"\n<i>Отчет сгенерирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard()
    )

# Обновление курса
@router.callback_query(F.data == "refresh_rate")
async def refresh_rate(callback: CallbackQuery):
    rate_service = RateService()
    await rate_service.update_rate()
    
    base_rate = await rate_service.get_current_base_rate()
    display_rate = await rate_service.get_display_rate()
    
    db = Database()
    await db.init()
    # Исправляем: используем DEFAULT_MARKUP_RUB вместо DEFAULT_MARKUP
    markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
    
    await callback.answer(f"✅ Курс обновлен: {display_rate:.2f} ₽", show_alert=True)
    
    await callback.message.edit_text(
        f"📊 <b>Текущие курсы (обновлено)</b>\n\n"
        f"• Базовый курс: <b>{base_rate:.2f} ₽</b>\n"
        f"• Курс с наценкой ({markup_rub} ₽): <b>{display_rate:.2f} ₽</b>\n\n"
        f"Прибыль с 1 USDT: <b>{display_rate - base_rate:.2f} ₽</b>",
        reply_markup=get_admin_main_menu()
    )

# Команда rate для админа
# Команда rate для админа
@router.message(Command("rate"))
async def admin_rate_command(message: Message):
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "admin":
        await message.answer("❌ У вас нет доступа к этой команде")
        return
    
    rate_service = RateService()
    
    base_rate = await rate_service.get_current_base_rate()
    display_rate = await rate_service.get_display_rate()
    
    db = Database()
    await db.init()
    # Исправляем: получаем наценку в рублях
    markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
    
    rate_info = rate_service.get_rate_info()
    
    await message.answer(
        f"📊 <b>Детальная информация о курсах</b>\n\n"
        f"• Базовый курс: <b>{base_rate:.2f} ₽</b>\n"
        f"• Курс для клиентов: <b>{display_rate:.2f} ₽</b>\n"
        f"• Наценка: <b>{markup_rub} ₽</b>\n"
        f"• Прибыль с 1 USDT: <b>{display_rate - base_rate:.2f} ₽</b>\n"
        f"• Последнее обновление: {rate_info['last_update']}\n\n"
        f"<i>API: {Config.RATE_API_URL}</i>"
    )

# Команда auth для активации токена
@router.message(Command("auth"))
async def auth_command(message: Message):
    try:
        token = message.text.split()[1]
    except IndexError:
        await message.answer(
            "❌ Неверный формат команды.\n\n"
            "Использование: <code>/auth ваш_токен</code>\n\n"
            "Получите токен у администратора."
        )
        return
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(AuthToken).where(
            AuthToken.token == token,
            AuthToken.is_active == True,
            AuthToken.user_id == None
        )
        result = await session.execute(query)
        auth_token = result.scalar_one_or_none()
        
        if not auth_token:
            await message.answer(
                "❌ Токен не найден, неактивен или уже активирован.\n\n"
                "Проверьте правильность токена или обратитесь к администратору."
            )
            return
        
        # Проверяем срок действия с правильным сравнением
        if auth_token.expires_at:
            # Приводим к offset-naive для сравнения
            expires_at_naive = auth_token.expires_at.replace(tzinfo=None) if auth_token.expires_at.tzinfo else auth_token.expires_at
            now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
            
            if expires_at_naive < now_naive:
                await message.answer(
                    "❌ Срок действия токена истек.\n\n"
                    "Обратитесь к администратору для получения нового токена."
                )
                return
        
        auth_token.user_id = message.from_user.id
        await session.commit()
        
        await message.answer(
            f"✅ Аутентификация успешна!\n\n"
            f"Ваша роль: <b>{auth_token.role.upper()}</b>\n\n"
            f"Теперь вы можете принимать заявки.\n"
            f"Используйте команду /start для обновления меню."
        )


# Обработчики навигации
@router.callback_query(F.data == "back")
async def back_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    
    if user_role == "admin":
        await callback.message.edit_text(
            "👑 <b>Панель администратора</b>\n\n"
            "Выберите раздел:",
            reply_markup=get_admin_main_menu()
        )
    else:
        await callback.message.edit_text(
            "🏠 Главное меню",
            reply_markup=get_main_menu(user_role)
        )
    
    await callback.answer()

@router.callback_query(F.data == "main_menu")
async def main_menu_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    
    await callback.message.edit_text(
        "🏠 Главное меню",
        reply_markup=get_main_menu(user_role)
    )
    await callback.answer()

@router.message(Command("setup_approved_chat"))
async def setup_approved_chat_command(message: Message):
    """Команда для настройки чата завершенных заявок"""
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "admin":
        await message.answer("❌ У вас нет доступа к этой команде")
        return
    
    # Сохраняем ID текущего чата как чат завершенных заявок
    chat_id = message.chat.id
    chat_type = message.chat.type
    
    await db.init()
    await db.update_setting("approved_chat_id", str(chat_id), f"ID чата завершенных заявок (тип: {chat_type})")
    
    # Проверяем доступность чата
    try:
        # Отправляем тестовое сообщение
        await message.bot.send_message(
            chat_id=chat_id,
            text="✅ <b>Чат завершенных заявок настроен!</b>\n\n"
                 f"ID чата: <code>{chat_id}</code>\n"
                 f"Тип чата: {chat_type}\n\n"
                 "<i>Теперь завершенные заявки будут приходить в этот чат.</i>"
        )
        
        await message.answer(
            f"✅ <b>Чат завершенных заявок успешно настроен!</b>\n\n"
            f"ID чата: <code>{chat_id}</code>\n"
            f"Тип чата: {chat_type}\n\n"
            f"<i>Тестовая отправка прошла успешно.</i>"
        )
    except Exception as e:
        await message.answer(
            f"❌ <b>Ошибка настройки чата</b>\n\n"
            f"ID чата: <code>{chat_id}</code>\n"
            f"Ошибка: {str(e)}\n\n"
            f"<b>Проверьте:</b>\n"
            f"1. Бот добавлен в этот чат\n"
            f"2. У бота есть права на отправку сообщений"
        )
