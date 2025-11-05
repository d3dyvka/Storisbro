import json
import logging
import time
from channels.generic.websocket import AsyncWebsocketConsumer


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class AuthStatusConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        logger.info(f"[Consumer] Connect attempt")
        
        self.user = self.scope.get('user')
        logger.info(f"[Consumer] User from scope: {self.user}, authenticated: {getattr(self.user, 'is_authenticated', False)}")
        
        # Принимаем соединение в любом случае для отладки
        await self.accept()
        logger.info("[Consumer] WebSocket connection accepted")
        
        if not self.user or not hasattr(self.user, 'is_authenticated') or not self.user.is_authenticated:
            logger.warning("[Consumer] User not authenticated, sending error and closing")
            await self.send(text_data=json.dumps({
                'error': 'Authentication required',
                'authenticated': False
            }))
            await self.close(code=4001)
            return
        
        self.group_name = f"user_{self.user.id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        logger.info(f"[Consumer] Added to group: {self.group_name}")
        
        # Отправляем начальный статус
        await self.send_auth_status()
 
    async def disconnect(self, close_code):
        logger.info(f"[Consumer] Disconnect: {close_code}")
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
    
    async def send_auth_status(self):
        try:
            is_authenticated = bool(getattr(self.user, 'vk_user_id', None))
            response_data = {
                'authenticated': is_authenticated,
                'vk_user_id': getattr(self.user, 'vk_user_id', None),
                'user_id': self.user.id,
                'timestamp': int(time.time())
            }
            logger.info(f"[Consumer] Sending auth status: {response_data}")
            await self.send(text_data=json.dumps(response_data))
        except Exception as e:
            logger.error(f"[Consumer] Error sending auth status: {e}")
            await self.send(text_data=json.dumps({
                'error': str(e),
                'authenticated': False
            }))
