from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import CommandStart, Command
from decimal import Decimal
from sqlalchemy import select
import logging

from database import Database, ExchangeClaim, ClaimStatus
from keyboards.inline import *  # ВАЖНО: звездочка импортирует все функции
from services.exchange import ExchangeService
from services.validation import Validator
from services.security import SecurityService
from services.notification import NotificationService
from config import Config

router = Router()
logger = logging.getLogger(__name__)

class ExchangeStates(StatesGroup):
    waiting_rub_amount = State()
    waiting_bank_selection = State()
    confirm_exchange = State()
    waiting_payment_photo = State()
    waiting_sms_code = State()
    waiting_wallet = State()

# Команды
@router.message(CommandStart())
async def start_command(message: Message):
    if not message.from_user.username:
        await message.answer("⚠️ Для использования бота необходимо установить username в настройках Telegram.")
        return
    
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    await message.answer(
        f"🦊 Добро пожаловать в FOX Exchange!\n\n"
        f"Ваша роль: <b>{user_role.upper()}</b>",
        reply_markup=get_main_menu(user_role)
    )

@router.message(Command("rate"))
async def get_rate_command(message: Message):
    """Показать текущий курс клиенту (только с наценкой)"""
    from services.rate_service import RateService
    
    display_rate = await RateService().get_display_rate()
    
    await message.answer(
        f"📊 <b>Текущий курс</b>\n\n"
        f"1 USDT = <b>{display_rate:.2f} ₽</b>"
    )

# Обмен - начало
@router.callback_query(F.data == "start_exchange")
async def start_exchange(callback: CallbackQuery, state: FSMContext):
    if not callback.from_user.username:
        await callback.answer("⚠️ Установите username в Telegram", show_alert=True)
        return
    
    # Получаем настройки
    db = Database()
    await db.init()
    min_amount = await db.get_setting("min_rub_amount", str(Config.MIN_RUB_AMOUNT))
    max_amount = await db.get_setting("max_rub_amount", str(Config.MAX_RUB_AMOUNT))
    
    from services.rate_service import RateService
    rate_service = RateService()
    display_rate = await rate_service.get_display_rate()
    
    await callback.message.edit_text(
        f"💱 <b>Начать обмен RUB → USDT</b>\n\n"
        f"📊 Текущий курс: 1 USDT = {display_rate:.2f} ₽\n\n"
        f"Введите сумму в рублях:\n"
        f"• Минимум: {Validator.format_number(Decimal(min_amount))} ₽\n"
        f"• Максимум: {Validator.format_number(Decimal(max_amount))} ₽",
        reply_markup=get_cancel_keyboard()
    )
    
    await state.set_state(ExchangeStates.waiting_rub_amount)
    await callback.answer()

@router.message(ExchangeStates.waiting_rub_amount)
async def process_rub_amount(message: Message, state: FSMContext):
    await message.delete()
    
    # Получаем настройки
    db = Database()
    await db.init()
    min_amount = Decimal(await db.get_setting("min_rub_amount", str(Config.MIN_RUB_AMOUNT)))
    max_amount = Decimal(await db.get_setting("max_rub_amount", str(Config.MAX_RUB_AMOUNT)))
    
    is_valid, error_msg = Validator.validate_rub_amount_with_limits(message.text, min_amount, max_amount)
    if not is_valid:
        await message.answer(
            f"❌ {error_msg}\n\n"
            f"Введите сумму от {Validator.format_number(min_amount)} до {Validator.format_number(max_amount)} ₽:",
            reply_markup=get_cancel_keyboard(with_back=True)
        )
        return
    
    rub_amount = Decimal(message.text.replace(",", "."))
    await state.update_data(rub_amount=str(rub_amount))
    
    bank_keyboard = get_bank_selection_keyboard()
    await message.answer(
        f"✅ Сумма: {Validator.format_number(rub_amount)} ₽\n\n"
        f"<b>Выберите ваш банк для оплаты:</b>",
        reply_markup=bank_keyboard
    )
    
    await state.set_state(ExchangeStates.waiting_bank_selection)

@router.callback_query(F.data.startswith("bank_"), ExchangeStates.waiting_bank_selection)
async def select_bank(callback: CallbackQuery, state: FSMContext):
    bank_key = callback.data.split("_")[1]
    bank_name = Config.AVAILABLE_BANKS.get(bank_key, bank_key)
    
    data = await state.get_data()
    rub_amount = Decimal(data['rub_amount'])
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        try:
            exchange_service = ExchangeService()
            claim = await exchange_service.create_claim(
                session, callback.from_user.id, callback.from_user.username, rub_amount, bank_name
            )
        except Exception as e:
            logger.error(f"Ошибка создания заявки: {e}")
            # Используем короткое сообщение вместо полной трассировки
            await callback.answer(f"❌ Ошибка: проверьте базу данных", show_alert=True)
            return
    
    rub_formatted = Validator.format_number(rub_amount)
    usdt_formatted = Validator.format_number(round(claim.usdt_amount, 2))
    
    # Получаем наценку для отображения
    markup_rub = claim.display_rate - claim.base_rate
    
    await callback.message.edit_text(
        f"📊 <b>Детали обмена</b>\n\n"
        f"• Сумма: {rub_formatted} ₽\n"
        f"• Банк: {bank_name}\n"
        f"• Курс: {claim.display_rate:.2f} ₽ (базовый {claim.base_rate:.2f} ₽ + {markup_rub:.2f} ₽)\n"
        f"• К получению: {usdt_formatted} USDT\n"
        f"• Номер заявки: <code>{claim.claim_number}</code>\n\n"
        f"🎯 Курс зафиксирован на 30 минут\n"
        f"Подтвердите создание заявки:",
        reply_markup=get_confirmation_keyboard()
    )
    
    await state.update_data(claim_id=claim.id, bank=bank_name)
    await state.set_state(ExchangeStates.confirm_exchange)
    await callback.answer()

@router.callback_query(F.data == "confirm_exchange", ExchangeStates.confirm_exchange)
async def confirm_exchange(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    claim_id = data.get("claim_id")
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(ExchangeClaim.id == claim_id)
        result = await session.execute(query)
        claim = result.scalar_one()
        
        claim.status = ClaimStatus.NEW
        await session.commit()
    
    # Уведомляем админа
    notification_service = NotificationService()
    await notification_service.notify_new_claim_to_admin(claim, callback.bot)
    
    instruction = (
        f"✅ <b>Заявка создана!</b>\n\n"
        f"Номер заявки: <code>{claim.claim_number}</code>\n"
        f"Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
        f"Банк: {claim.client_bank}\n"
        f"К получению: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n\n"
        f"⏳ <b>Заявка отправлена на проверку администратору.</b>\n"
        f"Ожидайте подтверждения. Обычно это занимает 5-10 минут.\n\n"
        f"После одобрения админом вам придет инструкция по оплате."
    )
    
    await callback.message.edit_text(
        instruction,
        reply_markup=get_back_to_menu_keyboard()
    )
    
    await state.clear()
    await callback.answer()

# Обработка фото оплаты (после одобрения админа)
# Обработка фото оплаты (после одобрения админа и принятия менеджером)
@router.message(F.photo)
async def handle_payment_photo(message: Message):
    """Обработка фото оплаты от клиента"""
    photo = message.photo[-1]
    file_id = photo.file_id
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        # Ищем активную заявку пользователя в статусе ADMIN_APPROVED
        query = select(ExchangeClaim).where(
            ExchangeClaim.client_user_id == message.from_user.id,
            ExchangeClaim.status == ClaimStatus.ADMIN_APPROVED
        ).order_by(ExchangeClaim.created_at.desc()).limit(1)
        
        result = await session.execute(query)
        claim = result.scalar_one_or_none()
        
        if claim:
            # Сохраняем фото оплаты
            claim.payment_screenshot = file_id
            
            # Проверяем, есть ли уже назначенный менеджер
            if claim.manager_id:
                # Если менеджер уже назначен - отправляем фото менеджеру и меняем статус
                claim.status = ClaimStatus.PAYMENT_UPLOADED
                await session.commit()
                
                # Отправляем фото менеджеру с клавиатурой
                notification_service = NotificationService()
                await notification_service.send_photo_to_manager(claim, message.bot)
                
                await message.answer(
                    f"✅ <b>Фото оплаты получено!</b>\n\n"
                    f"Заявка <code>{claim.claim_number}</code>\n\n"
                    f"✅ Фото отправлено менеджеру.\n"
                    f"⏳ Менеджер проверит оплату и запросит SMS код.\n\n"
                    f"<i>Ожидайте запрос на SMS код от менеджера.</i>",
                    reply_markup=get_back_to_menu_keyboard()
                )
            else:
                # Если менеджера еще нет - сохраняем фото, НО НЕ МЕНЯЕМ статус!
                claim.status = ClaimStatus.ADMIN_APPROVED  # Оставляем тот же статус
                await session.commit()
                
                await message.answer(
                    f"✅ <b>Фото оплаты сохранено!</b>\n\n"
                    f"Заявка <code>{claim.claim_number}</code>\n\n"
                    f"📸 Фото оплаты сохранено в системе.\n"
                    f"⏳ Ожидайте, когда менеджер примет вашу заявку.\n\n"
                    f"<i>Как только менеджер примет заявку, он получит ваше фото.</i>",
                    reply_markup=get_back_to_menu_keyboard()
                )
        else:
            # Проверяем, есть ли заявка в другом статусе
            query = select(ExchangeClaim).where(
                ExchangeClaim.client_user_id == message.from_user.id,
                ExchangeClaim.status.in_([
                    ClaimStatus.PAYMENT_UPLOADED,
                    ClaimStatus.AWAITING_SMS,
                    ClaimStatus.SMS_VERIFIED
                ])
            ).order_by(ExchangeClaim.created_at.desc()).limit(1)
            
            result = await session.execute(query)
            claim = result.scalar_one_or_none()
            
            if claim:
                # Если заявка уже в процессе обработки
                await message.answer(
                    f"⚠️ <b>Заявка уже обрабатывается</b>\n\n"
                    f"Заявка <code>{claim.claim_number}</code>\n"
                    f"Текущий статус: {claim.status.get_display_name() if hasattr(claim.status, 'get_display_name') else claim.status.value}\n\n"
                    f"<i>Дождитесь следующих инструкций от менеджера.</i>",
                    reply_markup=get_back_to_menu_keyboard()
                )
            else:
                await message.answer(
                    "📋 У вас нет активных заявок, ожидающих оплату.\n"
                    "Начните новую заявку для обмена.",
                    reply_markup=get_back_to_menu_keyboard()
                )

# Обработка SMS кода
@router.message(F.text.regexp(r'^\d{4,6}$'))
async def handle_sms_code(message: Message):
    """Обработка SMS кода от клиента - отправляем менеджеру"""
    sms_code = message.text.strip()
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        # Ищем активную заявку пользователя в статусе PAYMENT_UPLOADED или AWAITING_SMS
        query = select(ExchangeClaim).where(
            ExchangeClaim.client_user_id == message.from_user.id,
            ExchangeClaim.status.in_([ClaimStatus.PAYMENT_UPLOADED, ClaimStatus.AWAITING_SMS])
        ).order_by(ExchangeClaim.created_at.desc()).limit(1)
        
        result = await session.execute(query)
        claim = result.scalar_one_or_none()
        
        if claim:
            claim.sms_code = sms_code
            claim.status = ClaimStatus.AWAITING_SMS
            await session.commit()
            
            # ОТПРАВЛЯЕМ SMS КОД МЕНЕДЖЕРУ
            notification_service = NotificationService()
            await notification_service.send_sms_code_to_manager(claim, message.bot, sms_code)
            
            await message.answer(
                f"✅ <b>SMS код принят!</b>\n\n"
                f"Заявка <code>{claim.claim_number}</code>\n"
                f"SMS код: <code>{sms_code}</code>\n\n"
                f"✅ SMS код отправлен менеджеру.\n"
                f"⏳ Ожидайте проверки менеджером.\n\n"
                f"<i>Менеджер проверит код и запросит TRC20 кошелек.</i>",
                reply_markup=get_back_to_menu_keyboard()
            )
        else:
            await message.answer(
                "📋 У вас нет заявок, ожидающих SMS код.\n"
                "Если вы отправили фото оплаты, дождитесь запроса на SMS код.",
                reply_markup=get_back_to_menu_keyboard()
            )

# Обработка TRC20 кошелька
@router.message(F.text.startswith('T'))
async def handle_wallet(message: Message):
    """Обработка TRC20 кошелька от клиента"""
    wallet = message.text.strip()
    
    # Проверяем формат кошелька
    if len(wallet) != 34 or not wallet.startswith('T'):
        await message.answer(
            "❌ Неверный формат кошелька.\n"
            "TRC20 кошелек должен начинаться с T и содержать 34 символа.\n"
            "Пример: <code>TAbcDEfGH1234567890IJKLMNOPQRSTUVWXYZ</code>",
            reply_markup=get_back_to_menu_keyboard()
        )
        return
    
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        # Ищем активную заявку пользователя в статусе AWAITING_USDT
        query = select(ExchangeClaim).where(
            ExchangeClaim.client_user_id == message.from_user.id,
            ExchangeClaim.status == ClaimStatus.AWAITING_USDT
        ).order_by(ExchangeClaim.created_at.desc()).limit(1)
        
        result = await session.execute(query)
        claim = result.scalar_one_or_none()
        
        if claim:
            claim.client_wallet = wallet
            await session.commit()
            
            # Уведомляем админа о кошельке
            notification_service = NotificationService()
            await notification_service.notify_wallet_received_to_admin(claim, message.bot)
            
            await message.answer(
                f"✅ <b>Кошелек принят!</b>\n\n"
                f"Заявка #{claim.claim_number}\n"
                f"Кошелек: <code>{wallet}</code>\n\n"
                f"<b>Ожидайте отправки {Validator.format_number(round(claim.usdt_amount, 2))} USDT.</b>\n"
                f"⏳ Админ отправит USDT в ближайшее время.",
                reply_markup=get_back_to_menu_keyboard()
            )
        else:
            await message.answer(
                "📋 У вас нет заявок, ожидающих кошелек.\n"
                "Если менеджер подтвердил оплату, дождитесь запроса на кошелек.",
                reply_markup=get_back_to_menu_keyboard()
            )

# Мои заявки
@router.callback_query(F.data == "my_claims")
async def show_my_claims(callback: CallbackQuery):
    db = Database()
    await db.init()
    
    async with db.async_session_maker() as session:
        query = select(ExchangeClaim).where(
            ExchangeClaim.client_user_id == callback.from_user.id
        ).order_by(ExchangeClaim.created_at.desc())
        
        result = await session.execute(query)
        claims = result.scalars().all()
    
    if not claims:
        await callback.message.edit_text(
            "📋 У вас еще нет заявок\n\n"
            "Начните обмен, чтобы создать первую заявку.",
            reply_markup=get_back_to_menu_keyboard()
        )
        return
    
    text = "📋 <b>Ваши заявки</b>\n\n"
    for claim in claims[:10]:
        status_texts = {
            "new": "🆕 Новая (ожидает админа)",
            "awaiting_admin_review": "👑 На проверке у админа",
            "admin_approved": "✅ Одобрена админом (оплатите)",
            "awaiting_payment": "💳 Ожидает оплаты",
            "payment_uploaded": "📸 Фото отправлено (ожидает SMS)",
            "awaiting_sms": "📱 Ожидает SMS код",
            "sms_verified": "✅ SMS проверен (ожидает кошелек)",
            "awaiting_usdt": "💼 Кошелек отправлен (ожидает USDT)",
            "rejected": "❌ Отклонена",
            "completed": "🎉 Завершена",
            "expired": "⏰ Истекла",
            "cancelled": "🚫 Отменена"
        }
        
        status_text = status_texts.get(claim.status.value, claim.status.value)
        
        text += (
            f"<code>{claim.claim_number}</code>\n"
            f"💵 {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"🔄 Статус: {status_text}\n"
            f"📅 {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
        )
    
    if len(text) > 4000:
        text = text[:4000] + "\n\n... (список сокращен)"
    
    await callback.message.edit_text(
        text,
        reply_markup=get_back_to_menu_keyboard()
    )
    await callback.answer()