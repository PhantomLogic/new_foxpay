from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command

from keyboards.inline import *  # ВАЖНО: звездочка импортирует все функции
from services.security import SecurityService
from database import Database
from config import Config

router = Router()

@router.message(Command("start"))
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
async def rate_command(message: Message):
    from services.rate_service import RateService
    
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    
    if user_role == Config.ROLE_CLIENT:
        display_rate = await RateService().get_display_rate()
        await message.answer(
            f"📊 <b>Текущий курс</b>\n\n"
            f"1 USDT = <b>{display_rate:.2f} ₽</b>"
        )
    else:
        # Для менеджеров и админов показываем оба курса
        base_rate, display_rate = await RateService().get_rate_with_markup()
        
        db = Database()
        await db.init()
        markup_rub = await db.get_setting("markup_rub", str(Config.DEFAULT_MARKUP_RUB))
        
        await message.answer(
            f"📊 <b>Текущие курсы</b>\n\n"
            f"• Базовый курс: <b>{base_rate:.2f} ₽</b>\n"
            f"• Курс с наценкой (+{markup_rub} ₽): <b>{display_rate:.2f} ₽</b>\n"
            f"• Разница: <b>{display_rate - base_rate:.2f} ₽</b>"
        )

# Добавляем обработчики для кнопок клиента
@router.callback_query(F.data == "current_rate")
async def current_rate_callback(callback: CallbackQuery):
    from services.rate_service import RateService
    
    display_rate = await RateService().get_display_rate()
    
    await callback.message.edit_text(
        f"📊 <b>Текущий курс</b>\n\n"
        f"1 USDT = <b>{display_rate:.2f} ₽</b>",
        reply_markup=get_back_to_menu_keyboard()
    )
    await callback.answer()

@router.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery):
    help_text = (
        "🦊 <b>FOX Exchange - Помощь</b>\n\n"
        "<b>Как начать обмен:</b>\n"
        "1. Нажмите <b>💱 Начать обмен</b>\n"
        "2. Введите сумму в рублях\n"
        "3. Выберите ваш банк\n"
        "4. Подтвердите заявку\n\n"
        
        "<b>Статусы заявок:</b>\n"
        "• 🆕 Новая - ожидает проверки\n"
        "• ✅ Одобрена - ожидает оплаты\n"
        "• 📸 Фото отправлено - проверяется\n"
        "• ✅ Завершена - USDT отправлены\n\n"
        
        "<b>Требования:</b>\n"
        "• Установите username в настройках Telegram\n"
        "• Оплачивайте только с банков из списка\n"
        "• Присылайте четкие скриншоты оплаты\n\n"
        
        "<b>Контакты:</b>\n"
        "По вопросам работы бота обращайтесь к администратору."
    )
    
    await callback.message.edit_text(
        help_text,
        reply_markup=get_back_to_menu_keyboard()
    )
    await callback.answer()

@router.message(Command("id"))
async def get_id_command(message: Message):
    await message.answer(
        f"👤 Ваш ID: <code>{message.from_user.id}</code>\n"
        f"👤 Username: @{message.from_user.username or 'не установлен'}\n\n"
        f"💬 ID чата: <code>{message.chat.id}</code>"
    )

@router.message(Command("role"))
async def get_role_command(message: Message):
    db = Database()
    user_role = await SecurityService.get_user_role(message.from_user.id, db)
    await message.answer(f"Ваша роль: <b>{user_role.upper()}</b>")

@router.callback_query(F.data == "cancel")
async def cancel_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
    await callback.message.edit_text(
        "Операция отменена",
        reply_markup=get_main_menu(user_role)
    )
    await callback.answer()

@router.callback_query(F.data == "back")
async def back_handler(callback: CallbackQuery, state: FSMContext):
    current_state = await state.get_state()
    if current_state:
        await state.clear()
    
    db = Database()
    user_role = await SecurityService.get_user_role(callback.from_user.id, db)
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