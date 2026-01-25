from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from database import ExchangeClaim, ClaimStatus, DailyStats
from services.validation import Validator

class ReportService:
    
    @staticmethod
    async def get_daily_report(session: AsyncSession, date=None) -> dict:
        """Получить отчет за день"""
        if date is None:
            date = datetime.now().date()
        
        start_date = datetime.combine(date, datetime.min.time())
        end_date = datetime.combine(date, datetime.max.time())
        
        # Все заявки за день
        query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        )
        result = await session.execute(query)
        all_claims = result.scalars().all()
        
        # Статистика
        total_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date
            )
        )
        total_result = await session.execute(total_query)
        total_count, total_rub, total_usdt = total_result.fetchone()
        
        # По статусам
        status_stats = {}
        for status in ClaimStatus:
            status_query = select(
                func.count(ExchangeClaim.id),
                func.sum(ExchangeClaim.rub_amount)
            ).where(
                and_(
                    ExchangeClaim.created_at >= start_date,
                    ExchangeClaim.created_at <= end_date,
                    ExchangeClaim.status == status
                )
            )
            status_result = await session.execute(status_query)
            count, amount = status_result.fetchone()
            status_stats[status.value] = {
                "count": count or 0,
                "amount": amount or Decimal("0")
            }
        
        # Завершенные сегодня
        completed_today_query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.status.in_([ClaimStatus.COMPLETED, ClaimStatus.REJECTED])
            )
        ).order_by(ExchangeClaim.created_at.desc())
        
        completed_result = await session.execute(completed_today_query)
        completed_claims = completed_result.scalars().all()
        
        # По менеджерам
        managers_query = select(
            ExchangeClaim.manager_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount')
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.manager_id.isnot(None)
            )
        ).group_by(ExchangeClaim.manager_id)
        
        managers_result = await session.execute(managers_query)
        managers_stats = {}
        for manager_id, count, amount in managers_result:
            if manager_id:
                managers_stats[str(manager_id)] = {
                    "count": count or 0,
                    "amount": amount or Decimal("0")
                }
        
        # По админам
        admins_query = select(
            ExchangeClaim.admin_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount')
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.admin_id.isnot(None)
            )
        ).group_by(ExchangeClaim.admin_id)
        
        admins_result = await session.execute(admins_query)
        admins_stats = {}
        for admin_id, count, amount in admins_result:
            if admin_id:
                admins_stats[str(admin_id)] = {
                    "count": count or 0,
                    "amount": amount or Decimal("0")
                }
        
        return {
            "date": date.strftime("%d.%m.%Y"),
            "total_claims": total_count or 0,
            "total_rub": total_rub or Decimal("0"),
            "total_usdt": total_usdt or Decimal("0"),
            "status_stats": status_stats,
            "managers_stats": managers_stats,
            "admins_stats": admins_stats,
            "completed_claims": completed_claims,
            "all_claims": all_claims
        }
    
    @staticmethod
    async def generate_report_text(report_data: dict) -> str:
        """Сгенерировать текст отчета"""
        text = f"📊 <b>ОТЧЕТ за {report_data['date']}</b>\n\n"
        
        text += f"<b>Общая статистика:</b>\n"
        text += f"• Всего заявок: {report_data['total_claims']}\n"
        text += f"• Общий оборот: {Validator.format_number(report_data['total_rub'])} ₽\n"
        text += f"• Обменяно USDT: {Validator.format_number(report_data['total_usdt'])}\n\n"
        
        text += f"<b>По статусам:</b>\n"
        for status, stats in report_data['status_stats'].items():
            if stats['count'] > 0:
                status_names = {
                    "new": "🆕 Новые",
                    "awaiting_admin_review": "👑 На проверке у админа",
                    "admin_approved": "✅ Одобрены админом",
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
                status_text = status_names.get(status, status)
                text += f"• {status_text}: {stats['count']} ({Validator.format_number(stats['amount'])} ₽)\n"
        
        if report_data['managers_stats']:
            text += f"\n<b>По менеджерам:</b>\n"
            for manager_id, stats in report_data['managers_stats'].items():
                if stats['count'] > 0:
                    text += f"• Менеджер {manager_id}: {stats['count']} заявок ({Validator.format_number(stats['amount'])} ₽)\n"
        
        if report_data['admins_stats']:
            text += f"\n<b>По админам:</b>\n"
            for admin_id, stats in report_data['admins_stats'].items():
                if stats['count'] > 0:
                    text += f"• Админ {admin_id}: {stats['count']} заявок ({Validator.format_number(stats['amount'])} ₽)\n"
        
        return text
    
    @staticmethod
    async def get_manager_report(session: AsyncSession, manager_id: int, date=None) -> dict:
        """Получить отчет по менеджеру"""
        if date is None:
            date = datetime.now().date()
        
        start_date = datetime.combine(date, datetime.min.time())
        end_date = datetime.combine(date, datetime.max.time())
        
        # Заявки, обработанные менеджером
        query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.manager_id == manager_id
            )
        )
        result = await session.execute(query)
        manager_claims = result.scalars().all()
        
        # Статистика
        stats_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount),
            func.sum(ExchangeClaim.profit_rub)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.manager_id == manager_id
            )
        )
        stats_result = await session.execute(stats_query)
        count, rub_amount, usdt_amount, profit_rub = stats_result.fetchone()
        
        return {
            "date": date.strftime("%d.%m.%Y"),
            "total_claims": count or 0,
            "total_rub": rub_amount or Decimal("0"),
            "total_usdt": usdt_amount or Decimal("0"),
            "total_profit": profit_rub or Decimal("0"),
            "claims": manager_claims
        }
    
    @staticmethod
    async def get_admin_report(session: AsyncSession, admin_id: int, date=None) -> dict:
        """Получить отчет по админу"""
        if date is None:
            date = datetime.now().date()
        
        start_date = datetime.combine(date, datetime.min.time())
        end_date = datetime.combine(date, datetime.max.time())
        
        # Заявки, проверенные админом
        query = select(ExchangeClaim).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.admin_id == admin_id
            )
        )
        result = await session.execute(query)
        admin_claims = result.scalars().all()
        
        # Статистика
        stats_query = select(
            func.count(ExchangeClaim.id),
            func.sum(ExchangeClaim.rub_amount),
            func.sum(ExchangeClaim.usdt_amount)
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.admin_id == admin_id
            )
        )
        stats_result = await session.execute(stats_query)
        count, rub_amount, usdt_amount = stats_result.fetchone()
        
        return {
            "date": date.strftime("%d.%m.%Y"),
            "total_claims": count or 0,
            "total_rub": rub_amount or Decimal("0"),
            "total_usdt": usdt_amount or Decimal("0"),
            "claims": admin_claims
        }
    
    @staticmethod
    async def get_period_report(session: AsyncSession, days: int) -> dict:
        """Получить отчет за период (дней)"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        # Статистика за период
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
                "amount": day_amount or Decimal("0"),
                "profit": day_profit or Decimal("0")
            })
        
        # Топ менеджеров
        top_managers_query = select(
            ExchangeClaim.manager_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount'),
            func.sum(ExchangeClaim.profit_rub).label('profit')
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.manager_id.isnot(None)
            )
        ).group_by(ExchangeClaim.manager_id).order_by(func.sum(ExchangeClaim.profit_rub).desc()).limit(5)
        
        top_result = await session.execute(top_managers_query)
        top_managers = []
        for manager_id, count, amount, profit in top_result:
            if manager_id:
                top_managers.append({
                    "manager_id": manager_id,
                    "count": count or 0,
                    "amount": amount or Decimal("0"),
                    "profit": profit or Decimal("0")
                })
        
        # Топ админов
        top_admins_query = select(
            ExchangeClaim.admin_id,
            func.count(ExchangeClaim.id).label('count'),
            func.sum(ExchangeClaim.rub_amount).label('amount')
        ).where(
            and_(
                ExchangeClaim.created_at >= start_date,
                ExchangeClaim.created_at <= end_date,
                ExchangeClaim.admin_id.isnot(None)
            )
        ).group_by(ExchangeClaim.admin_id).order_by(func.count(ExchangeClaim.id).desc()).limit(5)
        
        top_admins_result = await session.execute(top_admins_query)
        top_admins = []
        for admin_id, count, amount in top_admins_result:
            if admin_id:
                top_admins.append({
                    "admin_id": admin_id,
                    "count": count or 0,
                    "amount": amount or Decimal("0")
                })
        
        return {
            "period_days": days,
            "start_date": start_date.strftime("%d.%m.%Y"),
            "end_date": end_date.strftime("%d.%m.%Y"),
            "total_claims": total_count or 0,
            "total_rub": total_rub or Decimal("0"),
            "total_usdt": total_usdt or Decimal("0"),
            "total_profit_usdt": total_profit_usdt or Decimal("0"),
            "total_profit_rub": total_profit_rub or Decimal("0"),
            "daily_stats": daily_stats,
            "top_managers": top_managers,
            "top_admins": top_admins
        }
    
    @staticmethod
    async def generate_period_report_text(report_data: dict) -> str:
        """Сгенерировать текст отчета за период"""
        text = f"📈 <b>Отчет за {report_data['period_days']} дней</b>\n"
        text += f"<i>{report_data['start_date']} - {report_data['end_date']}</i>\n\n"
        
        text += f"<b>Общая статистика:</b>\n"
        text += f"• Всего заявок: {report_data['total_claims']}\n"
        text += f"• Общий оборот: {Validator.format_number(report_data['total_rub'])} ₽\n"
        text += f"• Обменяно USDT: {Validator.format_number(report_data['total_usdt'])}\n"
        text += f"• Прибыль в USDT: {Validator.format_number(report_data['total_profit_usdt'])}\n"
        text += f"• Прибыль в RUB: {Validator.format_number(report_data['total_profit_rub'])} ₽\n\n"
        
        if report_data['daily_stats']:
            text += f"<b>По дням:</b>\n"
            for day in report_data['daily_stats'][:7]:  # Последние 7 дней
                if day['count'] > 0:
                    text += f"• {day['date'].strftime('%d.%m')}: {day['count']} заявок ({Validator.format_number(day['amount'])} ₽)\n"
        
        if report_data['top_managers']:
            text += f"\n<b>Топ менеджеров по прибыли:</b>\n"
            for i, manager in enumerate(report_data['top_managers'], 1):
                text += f"{i}. ID {manager['manager_id']}: {manager['count']} заявок ({Validator.format_number(manager['profit'])} ₽ прибыли)\n"
        
        if report_data['top_admins']:
            text += f"\n<b>Топ админов по проверке:</b>\n"
            for i, admin in enumerate(report_data['top_admins'], 1):
                text += f"{i}. ID {admin['admin_id']}: {admin['count']} заявок проверено\n"
        
        text += f"\n<i>Отчет сгенерирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
        
        return text
    
    @staticmethod
    async def update_daily_stats_in_db(session: AsyncSession, date=None):
        """Обновить дневную статистику в таблице daily_stats"""
        if date is None:
            date = datetime.now().date()
        
        try:
            report_data = await ReportService.get_daily_report(session, date)
            
            # Проверяем, есть ли уже запись за эту дату
            from sqlalchemy import func
            check_query = select(DailyStats).where(func.date(DailyStats.date) == date)
            result = await session.execute(check_query)
            existing_stats = result.scalar_one_or_none()
            
            if existing_stats:
                # Обновляем существующую запись
                existing_stats.total_claims = report_data['total_claims']
                existing_stats.total_rub = report_data['total_rub']
                existing_stats.total_usdt = report_data['total_usdt']
                
                # Считаем завершенные и отклоненные
                completed_count = report_data['status_stats'].get('completed', {}).get('count', 0)
                rejected_count = report_data['status_stats'].get('rejected', {}).get('count', 0)
                existing_stats.completed_claims = completed_count
                existing_stats.rejected_claims = rejected_count
                
                # Прибыль
                total_profit_rub = Decimal("0")
                for claim in report_data['all_claims']:
                    if claim.profit_rub:
                        total_profit_rub += claim.profit_rub
                
                existing_stats.total_profit_rub = total_profit_rub
                existing_stats.updated_at = datetime.now(timezone.utc)
            else:
                # Создаем новую запись
                completed_count = report_data['status_stats'].get('completed', {}).get('count', 0)
                rejected_count = report_data['status_stats'].get('rejected', {}).get('count', 0)
                
                # Прибыль
                total_profit_rub = Decimal("0")
                for claim in report_data['all_claims']:
                    if claim.profit_rub:
                        total_profit_rub += claim.profit_rub
                
                daily_stats = DailyStats(
                    date=datetime.combine(date, datetime.min.time()),
                    total_claims=report_data['total_claims'],
                    completed_claims=completed_count,
                    rejected_claims=rejected_count,
                    total_rub=report_data['total_rub'],
                    total_usdt=report_data['total_usdt'],
                    total_profit_rub=total_profit_rub
                )
                session.add(daily_stats)
            
            await session.commit()
            print(f"✅ Дневная статистика обновлена за {date}")
            
        except Exception as e:
            print(f"❌ Ошибка обновления дневной статистики: {e}")