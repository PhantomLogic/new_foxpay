import secrets
from sqlalchemy import select
from database import AuthToken
from config import Config

class SecurityService:
    @staticmethod
    def generate_token() -> str:
        return secrets.token_hex(32)
    
    @staticmethod
    async def get_user_role(user_id: int, db) -> str:
        # Проверяем админа
        if user_id in Config.ADMIN_IDS:
            return "admin"
        
        await db.init()
        
        async with db.async_session_maker() as session:
            # Проверяем активированные и АКТИВНЫЕ токены
            query = select(AuthToken).where(
                AuthToken.user_id == user_id,
                AuthToken.is_active == True
            )
            result = await session.execute(query)
            token = result.scalar_one_or_none()
            
            if token and token.role == "manager":
                return "manager"
            
            return "client"
    
    @staticmethod
    async def deactivate_token(db, token_id: int = None, token_value: str = None):
        """Деактивировать токен"""
        await db.init()
        
        async with db.async_session_maker() as session:
            if token_id:
                query = select(AuthToken).where(AuthToken.id == token_id)
            elif token_value:
                query = select(AuthToken).where(AuthToken.token.like(f"{token_value}%"))
            else:
                return False
            
            result = await session.execute(query)
            token = result.scalar_one_or_none()
            
            if token:
                token.is_active = False
                await session.commit()
                return True
            
            return False
    
    @staticmethod
    async def create_manager_token(db, created_by: int) -> str:
        """Создать токен менеджера"""
        await db.init()
        
        async with db.async_session_maker() as session:
            token = secrets.token_hex(16)
            
            auth_token = AuthToken(
                token=token,
                role="manager",
                created_by=created_by,
                is_active=True
            )
            
            session.add(auth_token)
            await session.commit()
            
            return token
    
    @staticmethod
    async def activate_token(db, token: str, user_id: int) -> bool:
        """Активировать токен пользователем"""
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
                return False
            
            auth_token.user_id = user_id
            await session.commit()
            return True