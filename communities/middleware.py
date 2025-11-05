import jwt
import logging
import django
from channels.middleware import BaseMiddleware
from django.conf import settings
from urllib.parse import parse_qs
from asgiref.sync import sync_to_async
from rest_framework_simplejwt.settings import api_settings

logger = logging.getLogger("communities.middleware")

class JWTAuthMiddleware(BaseMiddleware):
    def __init__(self, inner):
        super().__init__(inner)
    
    async def __call__(self, scope, receive, send):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import AnonymousUser
        
        User = get_user_model()
        
        # Устанавливаем анонимного пользователя по умолчанию
        scope['user'] = AnonymousUser()
        
        query_string = scope.get("query_string", b"").decode()
        logger.info(f"[JWT MW] Query string: {query_string}")
        
        params = parse_qs(query_string)
        token = params.get("token", [None])[0]
        logger.info(f"[JWT MW] Token present: {bool(token)}")
        
        if token:
            try:
                secret_key = api_settings.SIGNING_KEY
                payload = jwt.decode(token, secret_key, algorithms=["HS256"])
                logger.info(f"[JWT MW] JWT decoded successfully for user_id: {payload.get('user_id')}")
                
                user = await sync_to_async(User.objects.get)(id=payload['user_id'])
                scope['user'] = user
                logger.info(f"[JWT MW] User set in scope: {user.id}")
                
            except jwt.ExpiredSignatureError:
                logger.warning("[JWT MW] Token expired")
                scope['user'] = AnonymousUser()
            except User.DoesNotExist:
                logger.warning("[JWT MW] User not found")
                scope['user'] = AnonymousUser()
            except Exception as e:
                logger.error(f"[JWT MW] JWT error: {e}")
                scope['user'] = AnonymousUser()
        else:
            logger.warning("[JWT MW] No token provided")
        
        # ВАЖНО: всегда передаем управление дальше
        return await self.inner(scope, receive, send)
