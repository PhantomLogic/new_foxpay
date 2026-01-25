from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select, func, and_
from decimal import Decimal
from datetime import datetime, timedelta, timezone
import logging

from database import Database, ExchangeClaim, ClaimStatus
from keyboards.inline import *  # ВАЖНО: звездочка импортирует все функции
from services.validation import Validator
from services.notification import NotificationService
from services.security import SecurityService
from config import Config
from services.rate_service import RateService

router = Router()
logger = logging.getLogger(__name__)

class ManagerStates(StatesGroup):
    waiting_sms_code = State()
    waiting_wallet = State()
    waiting_reject_reason = State()
    waiting_message = State()

# Команда /manager
@router.message(Command("manager"))
async def manager_command(message: Message):
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "manager":
        await message.answer("❌ У вас нет доступа к панели менеджера")
        return
    
    await message.answer(
        "👨‍💼 <b>Панель менеджера</b>\n\n"
        "Выберите действие:",
        reply_markup=get_manager_menu()
    )

# Главное меню менеджера
@router.callback_query(F.data == "manager_menu")
async def manager_menu_callback(callback: CallbackQuery):
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    
    if user_role != "manager":
        await callback.answer("❌ У вас нет доступа", show_alert=True)
        return
    
    await callback.message.edit_text(
        "👨‍💼 <b>Панель менеджера</b>\n\n"
        "Выберите действие:",
        reply_markup=get_manager_menu()
    )
    await callback.answer()

# Мои заявки
@router.callback_query(F.data == "manager_my_claims")
async def show_manager_claims(callback: CallbackQuery):
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    
    if user_role != "manager":
        await callback.answer("❌ У вас нет доступа", show_alert=True)
        return
    
    await db.init()
    
    async with db.async_session_maker() as session:
        # Получаем все заявки, назначенные этому менеджеру
        query = select(ExchangeClaim).where(
            ExchangeClaim.manager_id == callback.from_user.id
        ).order_by(ExchangeClaim.created_at.desc())
        
        result = await session.execute(query)
        claims = result.scalars().all()
    
    if not claims:
        await callback.message.edit_text(
            "📋 <b>Ваши заявки</b>\n\n"
            "У вас нет принятых заявок.",
            reply_markup=get_back_keyboard()
        )
        return
    
    text = f"📋 <b>Ваши заявки</b> ({len(claims)})\n\n"
    
    for claim in claims[:10]:  # Показываем первые 10
        status_icons = {
            "admin_approved": "✅",
            "payment_uploaded": "📸",
            "awaiting_sms": "📱",
            "sms_verified": "✅",
            "awaiting_usdt": "💼",
            "completed": "🎉",
            "rejected": "❌",
            "expired": "⏰",
            "cancelled": "🚫"
        }
        
        status_icon = status_icons.get(claim.status.value, '📝')
        
        text += (
            f"{status_icon} <code>{claim.claim_number}</code>\n"
            f"👤 @{claim.client_username}\n"
            f"💵 {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🔄 {claim.status.get_display_name() if hasattr(claim.status, 'get_display_name') else claim.status.value}\n"
            f"📅 {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
            f"⚡ /mclaim {claim.id}\n\n"
        )
    
    if len(claims) > 10:
        text += f"\n... и еще {len(claims) - 10} заявок\n"
    
    text += "<i>Для управления заявкой используйте команду /mclaim номер_заявки</i>"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard()
    )
    await callback.answer()

# Команда /mclaim для быстрого доступа к заявке
@router.message(Command("mclaim"))
async def handle_mclaim_command(message: Message):
    try:
        claim_id = int(message.text.split()[1])
    except (IndexError, ValueError):
        await message.answer(
            "❌ Неверный формат команды.\n\n"
            "Использование: <code>/mclaim номер_заявки</code>\n\n"
            "Пример: <code>/mclaim 1</code>"
        )
        return
    
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "manager":
        await message.answer("❌ У вас нет доступа к управлению заявками.")
        return
    
    await show_manager_claim_details(message, claim_id)

async def show_manager_claim_details(message: Message, claim_id: int):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one_or_none()
        
        if not claim:
            await message.answer("❌ Заявка не найдена.")
            return
        
        # Проверяем, что заявка назначена этому менеджеру
        if claim.manager_id != message.from_user.id:
            await message.answer("❌ Эта заявка не назначена вам.")
            return
        
        text = (
            f"📋 <b>ЗАЯВКА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"🆔 ID клиента: <code>{claim.client_user_id}</code>\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 К отправке: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"📊 Курс: {claim.display_rate:.2f} ₽ (базовый {claim.base_rate:.2f} ₽ + {claim.markup:.2f} ₽)\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
            f"⏰ Истекает: {claim.expires_at.strftime('%d.%m.%Y %H:%M') if claim.expires_at else 'Не указано'}\n\n"
            f"<b>Статус: {claim.status.get_display_name() if hasattr(claim.status, 'get_display_name') else claim.status.value}</b>\n"
        )
        
        if claim.payment_screenshot:
            text += f"\n📸 <i>Фото оплаты загружено</i>"
        
        if claim.sms_code:
            text += f"\n📱 SMS код: {claim.sms_code}"
        
        if claim.client_wallet:
            text += f"\n💼 Кошелек: <code>{claim.client_wallet}</code>"
    
    # Создаем клавиатуру в зависимости от статуса
    keyboard = InlineKeyboardBuilder()
    
    if claim.status == ClaimStatus.ADMIN_APPROVED:
        keyboard.row(
            InlineKeyboardButton(text="📸 Посмотреть фото", callback_data=f"view_photo_{claim.id}"),
            InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim.id}"),
        )
        keyboard.row(
            InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim.id}"),
        )
    elif claim.status == ClaimStatus.PAYMENT_UPLOADED:
        keyboard.row(
            InlineKeyboardButton(text="📸 Проверить фото", callback_data=f"view_photo_{claim.id}"),
            InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim.id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_SMS:
        keyboard.row(
            InlineKeyboardButton(text="✅ Подтвердить SMS", callback_data=f"verify_sms_{claim.id}"),
            InlineKeyboardButton(text="🔄 Запросить новый", callback_data=f"resend_sms_{claim.id}"),
        )
    elif claim.status == ClaimStatus.SMS_VERIFIED:
        keyboard.row(
            InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim.id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_USDT:
        keyboard.row(
            InlineKeyboardButton(text="👑 Уведомить админа", callback_data=f"notify_admin_{claim.id}"),
        )
    
    keyboard.row(
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim.id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="manager_my_claims")
    )
    
    await message.answer(
        text,
        reply_markup=keyboard.as_markup()
    )

# Принятие заявки менеджером
# Принятие заявки менеджером
@router.callback_query(F.data.startswith("accept_"))
async def accept_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[1])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        # Проверяем, что заявка еще не принята другим менеджером
        if claim.manager_id and claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка уже принята другим менеджером", show_alert=True)
            return
        
        if claim.status != ClaimStatus.ADMIN_APPROVED:
            await callback.answer("❌ Заявка не готова для принятия", show_alert=True)
            return
        
        # Назначаем заявку менеджеру
        claim.manager_id = callback.from_user.id
        await session.commit()
        
        # Если уже есть фото оплаты - отправляем его менеджеру
        if claim.payment_screenshot:
            notification_service = NotificationService()
            await notification_service.send_photo_to_manager(claim, callback.bot)
            
            await callback.answer("✅ Заявка принята! Фото оплаты уже загружено и отправлено вам.", show_alert=True)
        else:
            await callback.answer("✅ Заявка принята! Ожидайте фото оплаты от клиента.", show_alert=True)
        
        # Уведомляем клиента о назначении менеджера
        try:
            await callback.bot.send_message(
                chat_id=claim.client_user_id,
                text=f"👨‍💼 <b>Вашей заявкой занялся менеджер</b>\n\n"
                     f"Заявка <code>{claim.claim_number}</code>\n\n"
                     f"✅ Менеджер принял вашу заявку.\n\n"
                     f"<i>Если вы еще не отправили фото оплаты, отправьте его сейчас в этот чат.</i>"
            )
            
            # Если фото еще не загружено, напоминаем клиенту отправить его
            if not claim.payment_screenshot:
                await callback.bot.send_message(
                    chat_id=claim.client_user_id,
                    text=f"💳 <b>ПРИШЛИТЕ ФОТО ОПЛАТЫ</b>\n\n"
                         f"Заявка #{claim.claim_number}\n"
                         f"Сумма к оплате: <b>{Validator.format_number(claim.rub_amount)} ₽</b>\n"
                         f"Банк: <b>{claim.client_bank}</b>\n"
                         f"К получению: <b>{Validator.format_number(round(claim.usdt_amount, 2))} USDT</b>\n\n"
                         f"<b>Инструкция:</b>\n"
                         f"1. Создайте QR-Code на снятие в банкомате,\n"
                         f"2. Отправьте QR-Code(приложите скриншот)\n\n"
                         f"<i>Отправьте фото оплаты в этот чат.</i>"
                )
        except Exception as e:
            print(f"❌ Ошибка уведомления клиента: {e}")

# Просмотр фото оплаты
@router.callback_query(F.data.startswith("view_photo_"))
async def view_payment_photo(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        if not claim.payment_screenshot:
            await callback.answer("❌ Фото оплаты еще не загружено", show_alert=True)
            return
        
        # Отправляем фото
        try:
            from keyboards.inline import get_photo_view_keyboard
            
            await callback.bot.send_photo(
                chat_id=callback.from_user.id,
                photo=claim.payment_screenshot,
                caption=f"📸 <b>ФОТО ОПЛАТЫ #{claim.claim_number}</b>\n\n"
                       f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                       f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                       f"🏦 Банк: {claim.client_bank or 'Не указан'}\n\n"
                       f"<i>Проверьте корректность оплаты:</i>",
                reply_markup=get_photo_view_keyboard(claim_id)
            )
            
            # Отправляем отдельное сообщение с кнопками управления
            await callback.bot.send_message(
                chat_id=callback.from_user.id,
                text=f"⚡ <b>УПРАВЛЕНИЕ ФОТО ОПЛАТЫ #{claim.claim_number}</b>\n\n"
                     f"<b>Выберите действие:</b>",
                reply_markup=get_photo_view_keyboard(claim_id)
            )
            
        except Exception as e:
            print(f"❌ Ошибка отправки фото: {e}")
            await callback.answer("❌ Ошибка загрузки фото", show_alert=True)
    
    await callback.answer()

@router.callback_query(F.data.startswith("payment_problem_"))
async def payment_problem(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    # Используем edit_text для изменения сообщения
    await callback.message.edit_text(
        f"⚠️ <b>ПРОБЛЕМА С ОПЛАТОЙ #{claim_id}</b>\n\n"
        f"Выберите тип проблемы:",
        reply_markup=get_problem_payment_keyboard(claim_id)
    )
    await callback.answer()

# Обработчики проблем с оплатой
@router.callback_query(F.data.startswith("problem_wrong_amount_"))
async def problem_wrong_amount(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[3])
    await handle_payment_problem(callback, claim_id, "Неверная сумма оплаты")

@router.callback_query(F.data.startswith("problem_wrong_details_"))
async def problem_wrong_details(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[3])
    await handle_payment_problem(callback, claim_id, "Неверные реквизиты")

@router.callback_query(F.data.startswith("problem_no_proof_"))
async def problem_no_proof(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[3])
    await handle_payment_problem(callback, claim_id, "Нет подтверждения оплаты")

@router.callback_query(F.data.startswith("problem_other_"))
async def problem_other(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[3])
    await handle_payment_problem(callback, claim_id, "Другая проблема с оплатой")

async def handle_payment_problem(callback: CallbackQuery, claim_id: int, reason: str):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Уведомляем клиента о проблеме
        try:
            await callback.bot.send_message(
                chat_id=claim.client_user_id,
                text=f"⚠️ <b>ПРОБЛЕМА С ОПЛАТОЙ</b>\n\n"
                     f"Заявка <code>{claim.claim_number}</code>\n\n"
                     f"❌ Менеджер сообщил о проблеме с оплатой.\n"
                     f"Причина: <b>{reason}</b>\n\n"
                     f"<i>Пожалуйста, проверьте правильность оплаты и свяжитесь с менеджером.</i>"
            )
        except Exception as e:
            print(f"❌ Ошибка уведомления клиента: {e}")
    
    await callback.message.edit_text(
        f"⚠️ <b>ПРОБЛЕМА СООБЩЕНА КЛИЕНТУ #{claim.claim_number}</b>\n\n"
        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
        f"❌ Причина: {reason}\n\n"
        f"<i>Клиент уведомлен о проблеме с оплатой.</i>",
        reply_markup=InlineKeyboardBuilder()
            .row(
                InlineKeyboardButton(text="🔄 Обновить статус", callback_data=f"refresh_{claim_id}"),
                InlineKeyboardButton(text="◀️ Назад к заявкам", callback_data="manager_my_claims"),
            )
            .as_markup()
    )
    await callback.answer()

# Подтверждение фото оплаты
@router.callback_query(F.data.startswith("payment_ok_"))
async def confirm_payment_photo(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Обновляем статус
        claim.status = ClaimStatus.PAYMENT_UPLOADED
        await session.commit()
        
        # Запрашиваем SMS код у клиента
        notification_service = NotificationService()
        await notification_service.ask_for_sms(claim, callback.bot)
        
        # Используем edit_text вместо edit_caption
        await callback.message.edit_text(
            f"✅ <b>ФОТО ПОДТВЕРЖДЕНО #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n\n"
            f"<i>Клиенту отправлен запрос на SMS код.</i>",
            reply_markup=get_sms_management_keyboard(claim_id)
        )
    
    await callback.answer()

# Запрос SMS кода
@router.callback_query(F.data.startswith("req_sms_"))
async def request_sms_code(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Обновляем статус
        claim.status = ClaimStatus.AWAITING_SMS
        await session.commit()
        
        # Запрашиваем SMS код у клиента
        notification_service = NotificationService()
        await notification_service.ask_for_sms(claim, callback.bot)
        
        await callback.answer("✅ Клиенту отправлен запрос на SMS код")
    
    # Используем edit_text вместо edit_caption
    await callback.message.edit_text(
        f"📱 <b>ЗАПРОС SMS КОДА #{claim.claim_number}</b>\n\n"
        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n\n"
        f"<i>Ожидайте SMS код от клиента...</i>",
        reply_markup=get_sms_management_keyboard(claim_id)
    )


# Подтверждение SMS кода
@router.callback_query(F.data.startswith("verify_sms_"))
async def verify_sms_code(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        if not claim.sms_code:
            await callback.answer("❌ SMS код еще не получен", show_alert=True)
            return
        
        # Обновляем статус
        claim.status = ClaimStatus.SMS_VERIFIED
        claim.sms_verified = True
        await session.commit()
        
        # Уведомляем клиента
        await callback.bot.send_message(
            chat_id=claim.client_user_id,
            text=f"✅ <b>SMS код подтвержден!</b>\n\n"
                 f"Заявка <code>{claim.claim_number}</code>\n\n"
                 f"✅ Менеджер подтвердил SMS код.\n\n"
                 f"<i>Ожидайте запрос на TRC20 кошелек от менеджера.</i>"
        )
        
        # Показываем менеджеру клавиатуру для запроса кошелька
        from keyboards.inline import get_wallet_request_keyboard
        
        await callback.message.edit_text(
            f"✅ <b>SMS КОД ПОДТВЕРЖДЕН #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"📱 SMS код: {claim.sms_code}\n\n"
            f"<i>SMS код успешно подтвержден!</i>\n\n"
            f"<b>Теперь запросите TRC20 кошелек у клиента:</b>",
            reply_markup=get_wallet_request_keyboard(claim_id)
        )
    
    await callback.answer()

@router.callback_query(F.data.startswith("wrong_sms_"))
async def wrong_sms_code(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Сбрасываем SMS код
        claim.sms_code = None
        await session.commit()
        
        # Уведомляем клиента
        await callback.bot.send_message(
            chat_id=claim.client_user_id,
            text=f"⚠️ <b>SMS код отклонен</b>\n\n"
                 f"Заявка <code>{claim.claim_number}</code>\n\n"
                 f"❌ Менеджер сообщил, что SMS код неверный.\n\n"
                 f"<b>Отправьте правильный SMS код:</b>\n"
                 f"Или дождитесь, пока менеджер запросит новый код."
        )
        
        await callback.message.edit_text(
            f"❌ <b>SMS КОД ОТКЛОНЕН #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n\n"
            f"<i>Клиент уведомлен о неверном коде.</i>\n\n"
            f"<b>Что делать дальше:</b>",
            reply_markup=InlineKeyboardBuilder()
                .row(
                    InlineKeyboardButton(text="📱 Запросить новый SMS", callback_data=f"req_sms_{claim_id}"),
                    InlineKeyboardButton(text="👁️ Посмотреть фото", callback_data=f"view_photo_{claim_id}"),
                )
                .row(
                    InlineKeyboardButton(text="🔄 Обновить статус", callback_data=f"refresh_{claim_id}"),
                )
                .as_markup()
        )
    
    await callback.answer()

@router.callback_query(F.data.startswith("resend_sms_"))
async def resend_sms_request(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Сбрасываем SMS код
        claim.sms_code = None
        claim.status = ClaimStatus.PAYMENT_UPLOADED  # Возвращаем к статусу проверки фото
        await session.commit()
        
        # Запрашиваем новый SMS код у клиента
        notification_service = NotificationService()
        await notification_service.ask_for_sms(claim, callback.bot)
        
        await callback.message.edit_text(
            f"📱 <b>НОВЫЙ ЗАПРОС SMS КОДА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n\n"
            f"<i>Клиенту отправлен запрос на новый SMS код.</i>\n\n"
            f"<b>Ожидайте новый код от клиента...</b>",
            reply_markup=InlineKeyboardBuilder()
                .row(
                    InlineKeyboardButton(text="🔄 Обновить статус", callback_data=f"refresh_{claim_id}"),
                )
                .as_markup()
        )
    
    await callback.answer()



# Запрос кошелька
@router.callback_query(F.data.startswith("req_wallet_"))
async def request_wallet(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        # Обновляем статус
        claim.status = ClaimStatus.AWAITING_USDT
        await session.commit()
        
        # Запрашиваем кошелек у клиента
        notification_service = NotificationService()
        await notification_service.ask_for_wallet(claim, callback.bot)
    
    # Используем edit_text вместо edit_caption
    await callback.message.edit_text(
        f"💼 <b>ЗАПРОС КОШЕЛЬКА #{claim.claim_number}</b>\n\n"
        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n\n"
        f"<i>Ожидайте TRC20 кошелек от клиента...</i>",
        reply_markup=get_wallet_management_keyboard(claim_id)
    )
    await callback.answer()

# Подтверждение кошелька
@router.callback_query(F.data.startswith("verify_wallet_"))
async def verify_wallet(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[2])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        if not claim.client_wallet:
            await callback.answer("❌ Кошелек еще не получен", show_alert=True)
            return
        
        # Обновляем статус
        claim.status = ClaimStatus.AWAITING_USDT
        await session.commit()
        
        # Уведомляем админа о готовности заявки
        notification_service = NotificationService()
        await notification_service.notify_wallet_received_to_admin(claim, callback.bot)
    
    # Используем edit_text вместо edit_caption
    await callback.message.edit_text(
        f"✅ <b>КОШЕЛЕК ПОДТВЕРЖДЕН #{claim.claim_number}</b>\n\n"
        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
        f"💼 Кошелек: <code>{claim.client_wallet}</code>\n\n"
        f"<i>Админ уведомлен о готовности заявки.</i>",
        reply_markup=get_back_keyboard()
    )
    await callback.answer()

# Отклонение заявки менеджером
@router.callback_query(F.data.startswith("reject_"))
async def reject_claim_start(callback: CallbackQuery, state: FSMContext):
    claim_id = int(callback.data.split("_")[1])
    
    await state.update_data(claim_id=claim_id)
    
    await callback.message.answer(
        "❌ <b>Отклонение заявки</b>\n\n"
        "Введите причину отклонения заявки:",
        reply_markup=get_back_keyboard()
    )
    
    await state.set_state(ManagerStates.waiting_reject_reason)
    await callback.answer()

@router.message(ManagerStates.waiting_reject_reason)
async def reject_claim_process(message: Message, state: FSMContext):
    reason = message.text.strip()
    data = await state.get_data()
    claim_id = data.get("claim_id")
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != message.from_user.id:
            await message.answer("❌ Заявка не назначена вам")
            await state.clear()
            return
        
        claim.status = ClaimStatus.REJECTED
        claim.rejected_by = message.from_user.id
        claim.rejected_reason = reason
        claim.rejected_at = datetime.utcnow()
        await session.commit()
        
        # Уведомляем клиента
        notification_service = NotificationService()
        await notification_service.notify_claim_rejected(claim, message.bot, reason)
        
        # Отправляем в чат завершенных заявок
        await notification_service.send_to_approved_chat(
            claim,
            message.bot,
            f"❌ <b>ЗАЯВКА ОТКЛОНЕНА МЕНЕДЖЕРОМ #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"👨‍💼 Отклонил менеджер: {message.from_user.id}\n"
            f"❌ Причина: {reason}"
        )
    
    await message.answer(
        f"✅ <b>Заявка отклонена</b>\n\n"
        f"Заявка <code>{claim.claim_number}</code> отклонена.\n"
        f"Клиент уведомлен.",
        reply_markup=get_back_keyboard()
    )
    
    await state.clear()

# Обновление статуса заявки
@router.callback_query(F.data.startswith("refresh_"))
async def refresh_claim(callback: CallbackQuery):
    claim_id = int(callback.data.split("_")[1])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        if claim.manager_id != callback.from_user.id:
            await callback.answer("❌ Заявка не назначена вам", show_alert=True)
            return
        
        text = (
            f"📋 <b>ЗАЯВКА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 К отправке: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            f"<b>Статус: {claim.status.get_display_name() if hasattr(claim.status, 'get_display_name') else claim.status.value}</b>\n"
        )
        
        if claim.payment_screenshot:
            text += f"\n📸 <i>Фото оплаты загружено</i>"
        
        if claim.sms_code:
            text += f"\n📱 SMS код: {claim.sms_code}"
        
        if claim.client_wallet:
            text += f"\n💼 Кошелек: <code>{claim.client_wallet}</code>"
    
    # Создаем клавиатуру в зависимости от статуса
    keyboard = InlineKeyboardBuilder()
    
    if claim.status == ClaimStatus.ADMIN_APPROVED:
        keyboard.row(
            InlineKeyboardButton(text="📸 Посмотреть фото", callback_data=f"view_photo_{claim.id}"),
            InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim.id}"),
        )
        keyboard.row(
            InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim.id}"),
        )
    elif claim.status == ClaimStatus.PAYMENT_UPLOADED:
        keyboard.row(
            InlineKeyboardButton(text="📸 Проверить фото", callback_data=f"view_photo_{claim.id}"),
            InlineKeyboardButton(text="📱 Запросить SMS", callback_data=f"req_sms_{claim.id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_SMS:
        keyboard.row(
            InlineKeyboardButton(text="✅ Подтвердить SMS", callback_data=f"verify_sms_{claim.id}"),
            InlineKeyboardButton(text="🔄 Запросить новый", callback_data=f"resend_sms_{claim.id}"),
        )
    elif claim.status == ClaimStatus.SMS_VERIFIED:
        keyboard.row(
            InlineKeyboardButton(text="💼 Запросить кошелек", callback_data=f"req_wallet_{claim.id}"),
        )
    elif claim.status == ClaimStatus.AWAITING_USDT:
        keyboard.row(
            InlineKeyboardButton(text="👑 Уведомить админа", callback_data=f"notify_admin_{claim.id}"),
        )
    
    keyboard.row(
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim.id}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="manager_my_claims")
    )
    
    await callback.message.edit_text(
        text,
        reply_markup=keyboard.as_markup()
    )
    await callback.answer()

# Статистика менеджера
@router.callback_query(F.data == "manager_stats")
@router.message(Command("mstats"))
async def show_manager_stats(callback_or_message):
    if isinstance(callback_or_message, CallbackQuery):
        callback = callback_or_message
        message = callback.message
        from_user = callback.from_user
    else:
        message = callback_or_message
        from_user = callback_or_message.from_user
    
    db = Database()
    user_role = await SecurityService.get_user_role(from_user.id, db)
    
    if user_role != "manager":
        if isinstance(callback_or_message, CallbackQuery):
            await callback.answer("❌ У вас нет доступа", show_alert=True)
        else:
            await message.answer("❌ У вас нет доступа к статистике менеджера")
        return
    
    await db.init()
    
    async with db.async_session_maker() as session:
        # Сегодняшняя дата
        today = datetime.now().date()
        start_today = datetime.combine(today, datetime.min.time())
        end_today = datetime.combine(today, datetime.max.time())
        
        # За сегодня
        today_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            and_(
                ExchangeClaim.manager_id == from_user.id,
                ExchangeClaim.created_at >= start_today,
                ExchangeClaim.created_at <= end_today
            )
        )
        
        today_result = await session.execute(today_query)
        today_count, today_amount, today_profit = today_result.fetchone()
        
        # За все время
        total_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            ExchangeClaim.manager_id == from_user.id
        )
        
        total_result = await session.execute(total_query)
        total_count, total_amount, total_profit = total_result.fetchone()
        
        # По статусам
        status_query = select(
            ExchangeClaim.status,
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount)
        ).where(
            ExchangeClaim.manager_id == from_user.id
        ).group_by(ExchangeClaim.status)
        
        status_result = await session.execute(status_query)
        status_stats = status_result.fetchall()
        
        # Последние 5 завершенных заявок
        recent_query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.manager_id == from_user.id,
                ExchangeClaim.status == ClaimStatus.COMPLETED
            )
        ).order_by(ExchangeClaim.completed_at.desc()).limit(5)
        
        recent_result = await session.execute(recent_query)
        recent_claims = recent_result.scalars().all()
    
    text = (
        f"📊 <b>СТАТИСТИКА МЕНЕДЖЕРА</b>\n\n"
        
        f"<b>За сегодня ({today.strftime('%d.%m.%Y')}):</b>\n"
        f"• Заявок: <b>{today_count or 0}</b>\n"
        f"• Оборот: <b>{Validator.format_number(today_amount or Decimal('0'))} ₽</b>\n"
        f"• Прибыль: <b>{Validator.format_number(today_profit or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>За все время:</b>\n"
        f"• Заявок: <b>{total_count or 0}</b>\n"
        f"• Оборот: <b>{Validator.format_number(total_amount or Decimal('0'))} ₽</b>\n"
        f"• Прибыль: <b>{Validator.format_number(total_profit or Decimal('0'))} ₽</b>\n\n"
        
        f"<b>По статусам:</b>\n"
    )
    
    for status, count, amount in status_stats:
        if count > 0:
            status_names = {
                "admin_approved": "✅ Одобрены",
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
    
    if recent_claims:
        text += f"\n<b>Последние завершенные заявки:</b>\n"
        for i, claim in enumerate(recent_claims, 1):
            text += (
                f"{i}. <code>{claim.claim_number}</code>\n"
                f"   💵 {Validator.format_number(claim.rub_amount)} ₽\n"
                f"   🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                f"   📅 {claim.completed_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            )
    
    text += f"\n<i>Статистика обновлена: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    
    if isinstance(callback_or_message, CallbackQuery):
        await callback.message.edit_text(
            text,
            reply_markup=get_back_keyboard()
        )
        await callback.answer()
    else:
        await message.answer(
            text,
            reply_markup=get_back_keyboard()
        )

# Текущий курс для менеджера
@router.callback_query(F.data == "manager_rate")
async def show_manager_rate(callback: CallbackQuery):
    rate_service = RateService()
    base_rate, display_rate = await rate_service.get_rate_with_markup()
    
    db = Database()
    await db.init()
    markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
    
    text = (
        f"📊 <b>ТЕКУЩИЕ КУРСЫ ДЛЯ МЕНЕДЖЕРА</b>\n\n"
        f"• Базовый курс (для системы): <b>{base_rate:.2f} ₽</b>\n"
        f"• Курс для клиентов: <b>{display_rate:.2f} ₽</b>\n"
        f"• Наценка: <b>{markup_rub} ₽</b>\n"
        f"• Прибыль с 1 USDT: <b>{display_rate - base_rate:.2f} ₽</b>\n\n"
        f"<i>Клиенты видят только курс: {display_rate:.2f} ₽</i>"
    )
    
    await callback.message.edit_text(
        text,
        reply_markup=get_manager_rate_keyboard()
    )
    await callback.answer()

# Обновление курса для менеджера
@router.callback_query(F.data == "refresh_manager_rate")
async def refresh_manager_rate(callback: CallbackQuery):
    rate_service = RateService()
    await rate_service.update_rate()
    
    base_rate, display_rate = await rate_service.get_rate_with_markup()
    
    db = Database()
    await db.init()
    markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
    
    text = (
        f"📊 <b>ТЕКУЩИЕ КУРСЫ (ОБНОВЛЕНО)</b>\n\n"
        f"• Базовый курс (для системы): <b>{base_rate:.2f} ₽</b>\n"
        f"• Курс для клиентов: <b>{display_rate:.2f} ₽</b>\n"
        f"• Наценка: <b>{markup_rub} ₽</b>\n"
        f"• Прибыль с 1 USDT: <b>{display_rate - base_rate:.2f} ₽</b>\n\n"
        f"<i>Клиенты видят только курс: {display_rate:.2f} ₽</i>"
    )
    
    await callback.message.edit_text(
        text,
        reply_markup=get_manager_rate_keyboard()
    )
    await callback.answer("✅ Курс обновлен")

# Чат менеджеров
@router.callback_query(F.data == "manager_chat")
async def show_manager_chat_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "💬 <b>Чат менеджеров</b>\n\n"
        "Выберите действие:",
        reply_markup=get_manager_chat_menu()
    )
    await callback.answer()

# Быстрые команды для менеджера
@router.callback_query(F.data == "manager_quick_cmds")
async def show_manager_quick_commands(callback: CallbackQuery):
    await callback.message.edit_text(
        "⚡ <b>Быстрые команды для менеджера</b>\n\n"
        "<b>Основные команды:</b>\n"
        "<code>/start</code> - Главное меню\n"
        "<code>/manager</code> - Панель менеджера\n"
        "<code>/mstats</code> - Статистика\n"
        "<code>/mclaim N</code> - Управление заявкой N\n"
        "<code>/mclaims</code> - Мои заявки\n\n"
        "<b>Примеры:</b>\n"
        "<code>/mclaim 123</code> - открыть заявку №123\n"
        "<code>/mstats</code> - показать статистику\n\n"
        "<i>Используйте эти команды в любом чате с ботом.</i>",
        reply_markup=get_manager_quick_commands()
    )
    await callback.answer()

# Команда /mclaims для быстрого просмотра заявок
@router.message(Command("mclaims"))
async def mclaims_command(message: Message):
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role != "manager":
        await message.answer("❌ У вас нет доступа к этой команде")
        return
    
    await db.init()
    
    async with db.async_session_maker() as session:
        # Получаем все заявки, назначенные этому менеджеру
        query = select(ExchangeClaim).where(
            ExchangeClaim.manager_id == message.from_user.id
        ).order_by(ExchangeClaim.created_at.desc())
        
        result = await session.execute(query)
        claims = result.scalars().all()
    
    if not claims:
        await message.answer(
            "📋 <b>Ваши заявки</b>\n\n"
            "У вас нет принятых заявок.",
            reply_markup=get_back_keyboard()
        )
        return
    
    active_claims = [c for c in claims if c.status not in [ClaimStatus.COMPLETED, ClaimStatus.REJECTED, ClaimStatus.EXPIRED, ClaimStatus.CANCELLED]]
    
    text = f"📋 <b>ВАШИ ЗАЯВКИ</b>\n\n"
    
    if active_claims:
        text += f"<b>Активные ({len(active_claims)}):</b>\n"
        for claim in active_claims[:5]:
            status_icons = {
                "admin_approved": "✅",
                "payment_uploaded": "📸",
                "awaiting_sms": "📱",
                "sms_verified": "✅",
                "awaiting_usdt": "💼"
            }
            
            status_icon = status_icons.get(claim.status.value, '📝')
            
            text += (
                f"{status_icon} <code>{claim.claim_number}</code>\n"
                f"👤 @{claim.client_username}\n"
                f"💵 {Validator.format_number(claim.rub_amount)} ₽\n"
                f"⚡ /mclaim {claim.id}\n\n"
            )
    
    completed_claims = [c for c in claims if c.status == ClaimStatus.COMPLETED]
    if completed_claims:
        text += f"\n<b>Завершенные ({len(completed_claims)}):</b>\n"
        for claim in completed_claims[:3]:
            text += (
                f"🎉 <code>{claim.claim_number}</code>\n"
                f"👤 @{claim.client_username}\n"
                f"💵 {Validator.format_number(claim.rub_amount)} ₽\n"
                f"📅 {claim.completed_at.strftime('%d.%m.%Y')}\n\n"
            )
    
    text += f"<i>Всего заявок: {len(claims)}</i>\n"
    text += f"<i>Для управления заявкой: /mclaim номер_заявки</i>"
    
    await message.answer(
        text,
        reply_markup=get_back_keyboard()
    )

# Навигация
@router.callback_query(F.data == "back")
async def manager_back_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    
    if user_role == "manager":
        await callback.message.edit_text(
            "👨‍💼 <b>Панель менеджера</b>\n\n"
            "Выберите действие:",
            reply_markup=get_manager_menu()
        )
    else:
        await callback.message.edit_text(
            "🏠 Главное меню",
            reply_markup=get_main_menu(user_role)
        )
    
    await callback.answer()