from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select
from datetime import datetime, timezone
import asyncio

from database import ExchangeClaim, ClaimStatus
from keyboards.inline import get_admin_claim_actions_keyboard, get_admin_send_usdt_keyboard
from services.validation import Validator
from config import Config

class NotificationService:
    
    @staticmethod
    async def notify_client_about_status(claim: ExchangeClaim, bot: Bot, message_text: str):
        """Уведомить клиента о статусе заявки"""
        try:
            await bot.send_message(
                chat_id=claim.client_user_id,
                text=message_text
            )
            print(f"✅ Клиент уведомлен о статусе #{claim.claim_number}")
        except Exception as e:
            print(f"❌ Ошибка уведомления клиента: {e}")
    
    @staticmethod
    async def send_sms_code_to_manager(claim: ExchangeClaim, bot: Bot, sms_code: str):
        """Отправить SMS код менеджеру С КЛАВИАТУРОЙ"""
        if not claim.manager_id:
            print("⚠️ У заявки нет назначенного менеджера")
            return
        
        try:
            # Импортируем клавиатуру здесь, чтобы избежать циклического импорта
            from keyboards.inline import get_sms_confirmation_keyboard
            
            keyboard = get_sms_confirmation_keyboard(claim.id)
            
            await bot.send_message(
                chat_id=claim.manager_id,
                text=f"📱 <b>SMS КОД ПОЛУЧЕН #{claim.claim_number}</b>\n\n"
                    f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                    f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                    f"📱 SMS код: <code>{sms_code}</code>\n\n"
                    f"<b>Проверьте код и подтвердите:</b>",
                reply_markup=keyboard
            )
            print(f"✅ SMS код отправлен менеджеру {claim.manager_id} с клавиатурой подтверждения")
        except Exception as e:
            print(f"❌ Ошибка отправки SMS кода менеджеру: {e}")
            
            # Пытаемся отправить без клавиатуры
            try:
                await bot.send_message(
                    chat_id=claim.manager_id,
                    text=f"📱 <b>SMS КОД ПОЛУЧЕН #{claim.claim_number}</b>\n\n"
                        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                        f"📱 SMS код: <code>{sms_code}</code>\n\n"
                        f"<i>Используйте команду: /mclaim {claim.id} для управления</i>"
                )
            except Exception as e2:
                print(f"❌ Ошибка отправки сообщения менеджеру: {e2}")
    
    @staticmethod
    async def send_to_admin(claim: ExchangeClaim, bot: Bot, message_text: str, keyboard: InlineKeyboardMarkup = None):
        from database import Database
        db = Database()
        await db.init()
        
        async with db.async_session_maker() as session:
            query = select(ExchangeClaim).where(ExchangeClaim.id == claim.id)
            result = await session.execute(query)
            fresh_claim = result.scalar_one()
            
            for admin_id in Config.ADMIN_IDS:
                try:
                    message = await bot.send_message(
                        chat_id=admin_id,
                        text=message_text,
                        reply_markup=keyboard
                    )
                    
                    fresh_claim.admin_notified_message_id = message.message_id
                    fresh_claim.admin_notification_sent = True
                    
                    await session.commit()
                    
                    return message.message_id
                except Exception as e:
                    print(f"❌ Ошибка отправки админу {admin_id}: {e}")
        return None
    
    @staticmethod
    async def send_photo_to_manager(claim: ExchangeClaim, bot: Bot):
        if not claim.manager_id:
            print(f"⚠️ Невозможно отправить фото: нет менеджера")
            return None
        
        try:
            # Проверяем, есть ли фото
            if not claim.payment_screenshot:
                print(f"⚠️ Нет фото для отправки менеджеру")
                return None
            
            # Отправляем фото менеджеру
            await bot.send_photo(
                chat_id=claim.manager_id,
                photo=claim.payment_screenshot,
                caption=f"📸 <b>ФОТО ОПЛАТЫ #{claim.claim_number}</b>\n\n"
                    f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                    f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                    f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
                    f"🔄 Статус: {claim.status.get_display_name() if hasattr(claim.status, 'get_display_name') else claim.status.value}\n\n"
                    f"<b>Действия:</b>"
            )
            
            # Отправляем отдельное сообщение с клавиатурой
            from keyboards.inline import get_manager_working_keyboard
            keyboard = get_manager_working_keyboard(claim.id)
            
            await bot.send_message(
                chat_id=claim.manager_id,
                text=f"⚡ <b>УПРАВЛЕНИЕ ЗАЯВКОЙ #{claim.claim_number}</b>\n\n"
                    f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                    f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                    f"🏦 Банк: {claim.client_bank or 'Не указан'}\n\n"
                    f"<b>Выберите действие:</b>",
                reply_markup=keyboard
            )
            
            print(f"✅ Фото и клавиатура отправлены менеджеру {claim.manager_id}")
            
        except Exception as e:
            print(f"❌ Ошибка отправки фото менеджеру: {e}")
            # Попробуем отправить просто сообщение с клавиатурой
            try:
                from keyboards.inline import get_manager_working_keyboard
                keyboard = get_manager_working_keyboard(claim.id)
                
                await bot.send_message(
                    chat_id=claim.manager_id,
                    text=f"📸 <b>КЛИЕНТ ОТПРАВИЛ ФОТО ОПЛАТЫ #{claim.claim_number}</b>\n\n"
                        f"👤 Клиент: @{claim.client_username or 'нет username'}\n"
                        f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                        f"🏦 Банк: {claim.client_bank or 'Не указан'}\n\n"
                        f"<b>Клиент отправил фото оплаты!</b>\n"
                        f"Выберите действие:",
                    reply_markup=keyboard
                )
                print(f"✅ Сообщение с клавиатурой отправлено менеджеру {claim.manager_id}")
            except Exception as e2:
                print(f"❌ Ошибка отправки сообщения менеджеру: {e2}")
        
    @staticmethod
    async def send_to_approved_chat_with_photo(claim: ExchangeClaim, bot: Bot, message_text: str):
        from database import Database
        db = Database()
        await db.init()
        
        approved_chat_id = await db.get_setting("approved_chat_id", Config.APPROVED_CHAT_ID)
        
        if not approved_chat_id:
            print("⚠️ Не указан ID чата завершенных заявок")
            return None
        
        try:
            if claim.payment_screenshot:
                message = await bot.send_photo(
                    chat_id=int(approved_chat_id),
                    photo=claim.payment_screenshot,
                    caption=message_text,
                    parse_mode="HTML"
                )
            else:
                message = await bot.send_message(
                    chat_id=int(approved_chat_id),
                    text=message_text,
                    parse_mode="HTML"
                )
            
            async with db.async_session_maker() as session:
                query = select(ExchangeClaim).where(ExchangeClaim.id == claim.id)
                result = await session.execute(query)
                fresh_claim = result.scalar_one()
                
                fresh_claim.approved_chat_message_id = message.message_id
                await session.commit()
            
            return message.message_id
        except Exception as e:
            print(f"❌ Ошибка отправки в чат завершенных: {e}")
            return None
    
    @staticmethod
    async def ask_for_payment(claim: ExchangeClaim, bot: Bot):
        try:
            await bot.send_message(
                chat_id=claim.client_user_id,
                text=f"💳 <b>ОПЛАТИТЕ ЗАЯВКУ</b>\n\n"
                     f"Заявка #{claim.claim_number}\n"
                     f"Сумма к оплате: <b>{Validator.format_number(claim.rub_amount)} ₽</b>\n"
                     f"Банк: <b>{claim.client_bank}</b>\n"
                     f"К получению: <b>{Validator.format_number(round(claim.usdt_amount, 2))} USDT</b>\n\n"
                     f"<b>Инструкция:</b>\n"
                     f"1. Создайте QR-Code на снятие в банкомате,\n"
                     f"2. Отправьте QR-Code(приложите скриншот)\n"
            )
        except Exception as e:
            print(f"❌ Ошибка запроса оплаты: {e}")
    
    @staticmethod
    async def ask_for_sms(claim: ExchangeClaim, bot: Bot):
        try:
            await bot.send_message(
                chat_id=claim.client_user_id,
                text=f"📱 <b>ВВЕДИТЕ SMS КОД</b>\n\n"
                     f"Заявка #{claim.claim_number}\n"
                     f"Для подтверждения оплаты введите SMS код из банка:\n\n"
                     f"<b>Введите 4-6 цифр из SMS:</b>"
            )
        except Exception as e:
            print(f"❌ Ошибка запроса SMS: {e}")
    
    @staticmethod
    async def ask_for_wallet(claim: ExchangeClaim, bot: Bot):
        try:
            await bot.send_message(
                chat_id=claim.client_user_id,
                text=f"💼 <b>ВВЕДИТЕ TRC20 КОШЕЛЕК</b>\n\n"
                     f"Заявка #{claim.claim_number}\n"
                     f"Сумма к получению: <b>{Validator.format_number(round(claim.usdt_amount, 2))} USDT</b>\n\n"
                     f"<b>Пожалуйста, введите адрес вашего TRC20 кошелька:</b>\n"
                     f"(Начинается с T, 34 символа)\n\n"
                     f"Пример: <code>TAbcDEfGH1234567890IJKLMNOPQRSTUVWXYZ</code>"
            )
        except Exception as e:
            print(f"❌ Ошибка запроса кошелька: {e}")
    
    @staticmethod
    async def notify_new_claim_to_admin(claim: ExchangeClaim, bot: Bot):
        message_text = (
            f"🆕 <b>НОВАЯ ЗАЯВКА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 К получению: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"📊 Курс: {claim.display_rate:.2f} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
            f"<b>Проверьте заявку:</b>"
        )
        
        from keyboards.inline import get_admin_claim_actions_keyboard
        await NotificationService.send_to_admin(
            claim, bot, message_text, get_admin_claim_actions_keyboard(claim.id)
        )
    
    @staticmethod
    async def notify_admin_approved_to_managers(claim: ExchangeClaim, bot: Bot):
        from database import Database
        from services.security import SecurityService
        
        db = Database()
        await db.init()
        
        async with db.async_session_maker() as session:
            from sqlalchemy import select
            from database import AuthToken
            
            query = select(AuthToken).where(
                AuthToken.role == "manager",
                AuthToken.is_active == True,
                AuthToken.user_id.isnot(None)
            )
            result = await session.execute(query)
            managers = result.scalars().all()
            
            if not managers:
                print("⚠️ Нет активных менеджеров для уведомления")
                return
            
            message_text = (
                f"✅ <b>НОВАЯ ЗАЯВКА #{claim.claim_number}</b>\n\n"
                f"👤 Клиент: @{claim.client_username}\n"
                f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                f"🪙 К получению: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
                f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
                f"⏰ Курс зафиксирован до: {claim.rate_locked_until.strftime('%H:%M')}\n\n"
                f"<b>Ожидает фото оплаты от клиента</b>\n\n"
                f"<i>Клиенту отправлен запрос на оплату.</i>"
            )
            
            accept_keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Принять заявку", 
                        callback_data=f"accept_{claim.id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="📋 Подробности",
                        callback_data=f"details_{claim.id}"
                    )
                ]
            ])
            
            sent_count = 0
            for manager in managers:
                try:
                    await bot.send_message(
                        chat_id=manager.user_id,
                        text=message_text,
                        reply_markup=accept_keyboard
                    )
                    sent_count += 1
                    print(f"✅ Заявка отправлена менеджеру {manager.user_id}")
                    
                    await asyncio.sleep(0.1)
                    
                except Exception as e:
                    print(f"❌ Ошибка отправки менеджеру {manager.user_id}: {e}")
            
            print(f"✅ Заявка отправлена {sent_count} менеджерам")
    
    @staticmethod
    async def notify_payment_uploaded_to_manager(claim: ExchangeClaim, bot: Bot):
        if not claim.manager_id:
            print("⚠️ У заявки нет назначенного менеджера")
            return
        
        try:
            await NotificationService.send_photo_to_manager(claim, bot)
            print(f"✅ Фото оплаты отправлено менеджеру {claim.manager_id}")
        except Exception as e:
            print(f"❌ Ошибка отправки фото менеджеру: {e}")
    
    @staticmethod
    async def notify_sms_verified(claim: ExchangeClaim, bot: Bot):
        if not claim.manager_id:
            return
        
        try:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="💼 Запросить кошелек",
                        callback_data=f"req_wallet_{claim.id}"
                    )
                ]
            ])
            
            await bot.send_message(
                chat_id=claim.manager_id,
                text=f"✅ <b>SMS КОД ПОДТВЕРЖДЕН #{claim.claim_number}</b>\n\n"
                     f"SMS код: {claim.sms_code}\n\n"
                     f"✅ Оплата полностью подтверждена!\n\n"
                     f"<b>Теперь запросите TRC20 кошелек у клиента:</b>",
                reply_markup=keyboard
            )
        except Exception as e:
            print(f"❌ Ошибка уведомления менеджера о SMS: {e}")
    
    @staticmethod
    async def notify_wallet_received_to_admin(claim: ExchangeClaim, bot: Bot):
        message_text = (
            f"💼 <b>ОТПРАВИТЬ USDT #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"🪙 Сумма: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"💼 Кошелек: <code>{claim.client_wallet}</code>\n"
            f"📱 SMS код: {claim.sms_code or 'Не требуется'}\n\n"
            f"<b>Отправьте USDT на указанный адрес</b>\n"
            f"После отправки нажмите кнопку ниже:"
        )
        
        await NotificationService.send_to_admin(
            claim, bot, message_text, get_admin_send_usdt_keyboard(claim.id)
        )
    
    @staticmethod
    async def notify_claim_completed_with_photo(claim: ExchangeClaim, bot: Bot):
        await bot.send_message(
            chat_id=claim.client_user_id,
            text=f"🎉 <b>USDT ОТПРАВЛЕНЫ!</b>\n\n"
                 f"Заявка <code>{claim.claim_number}</code>\n"
                 f"Сумма {Validator.format_number(round(claim.usdt_amount, 2))} USDT отправлена на ваш кошелек.\n\n"
                 f"💼 Кошелек: <code>{claim.client_wallet}</code>\n"
                 f"📊 Прибыль системы: {Validator.format_number(claim.profit_usdt)} USDT\n\n"
                 f"⏳ Обычно поступление занимает 5-30 минут.\n"
                 f"Проверьте баланс вашего кошелька."
        )
        
        if claim.manager_id:
            try:
                await bot.send_message(
                    chat_id=claim.manager_id,
                    text=f"✅ <b>ЗАЯВКА ЗАВЕРШЕНА #{claim.claim_number}</b>\n\n"
                         f"👤 Клиент: @{claim.client_username}\n"
                         f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                         f"🪙 Отправлено: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
                         f"💼 Кошелек: <code>{claim.client_wallet}</code>\n"
                         f"📊 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT\n\n"
                         f"<i>Админ отправил USDT клиенту.</i>"
                )
            except Exception as e:
                print(f"❌ Ошибка уведомления менеджера: {e}")
        
        completed_text = (
            f"✅ <b>ЗАЯВКА ВЫПОЛНЕНА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🪙 Отправлено: {Validator.format_number(round(claim.usdt_amount, 2))} USDT\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"💼 Кошелек: <code>{claim.client_wallet}</code>\n"
            f"📱 SMS код: {claim.sms_code or 'Не требуется'}\n"
            f"📊 Прибыль: {Validator.format_number(claim.profit_usdt)} USDT\n"
            f"👨‍💼 Менеджер: {claim.manager_id or 'Не назначен'}\n"
            f"👑 Админ: {claim.admin_id or 'Не указан'}\n"
            f"📅 Завершена: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        )
        
        await NotificationService.send_to_approved_chat_with_photo(claim, bot, completed_text)
    
    @staticmethod
    async def notify_claim_rejected(claim: ExchangeClaim, bot: Bot, reason: str):
        await bot.send_message(
            chat_id=claim.client_user_id,
            text=f"❌ <b>ЗАЯВКА ОТКЛОНЕНА</b>\n\n"
                 f"Заявка <code>{claim.claim_number}</code>\n"
                 f"Причина: {reason}\n\n"
                 f"Если у вас есть вопросы, обратитесь к менеджеру."
        )
        
        if claim.manager_id:
            try:
                await bot.send_message(
                    chat_id=claim.manager_id,
                    text=f"❌ <b>ЗАЯВКА ОТКЛОНЕНА #{claim.claim_number}</b>\n\n"
                         f"👤 Клиент: @{claim.client_username}\n"
                         f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                         f"❌ Причина: {reason}\n\n"
                         f"<i>Клиент уведомлен.</i>"
                )
            except Exception as e:
                print(f"❌ Ошибка уведомления менеджера: {e}")
        
        rejected_text = (
            f"❌ <b>ЗАЯВКА ОТКЛОНЕНА #{claim.claim_number}</b>\n\n"
            f"👤 Клиент: @{claim.client_username}\n"
            f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
            f"🏦 Банк: {claim.client_bank or 'Не указан'}\n"
            f"📅 Создана: {claim.created_at.strftime('%d.%m.%Y %H:%M')}\n"
            f"❌ Причина: {reason}"
        )
        
        await NotificationService.send_to_approved_chat_with_photo(claim, bot, rejected_text)
    
    @staticmethod
    async def notify_manager_claim_assigned(claim: ExchangeClaim, bot: Bot, manager_id: int):
        try:
            message_text = (
                f"✅ <b>ВЫ ПРИНЯЛИ ЗАЯВКУ #{claim.claim_number}</b>\n\n"
                f"👤 Клиент: @{claim.client_username}\n"
                f"💵 Сумма: {Validator.format_number(claim.rub_amount)} ₽\n"
                f"🏦 Банк: {claim.client_bank or 'Не указан'}\n\n"
                f"<b>Ожидайте фото оплаты от клиента...</b>\n\n"
                f"<i>Используйте команду для управления:</i>\n"
                f"<code>/mclaim {claim.id}</code>\n\n"
                f"<i>Когда клиент отправит фото оплаты, оно придет вам в этот чат.</i>"
            )
            
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⚡ Управлять заявкой",
                        callback_data=f"refresh_{claim.id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="📋 Мои заявки",
                        callback_data="manager_my_claims"
                    )
                ]
            ])
            
            await bot.send_message(
                chat_id=manager_id,
                text=message_text,
                reply_markup=keyboard
            )
        except Exception as e:
            print(f"❌ Ошибка отправки менеджеру: {e}")
    
    @staticmethod
    async def send_to_approved_chat(claim: ExchangeClaim, bot: Bot, message_text: str):
        from database import Database
        db = Database()
        await db.init()
        
        approved_chat_id = await db.get_setting("approved_chat_id", Config.APPROVED_CHAT_ID)
        
        if not approved_chat_id:
            print("⚠️ Не указан ID чата завершенных заявок")
            return None
        
        try:
            message = await bot.send_message(
                chat_id=int(approved_chat_id),
                text=message_text,
                parse_mode="HTML"
            )
            return message.message_id
        except Exception as e:
            print(f"❌ Ошибка отправки в чат: {e}")
            return None