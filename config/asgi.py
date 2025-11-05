import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from communities.consumers import AuthStatusConsumer
from communities.middleware import JWTAuthMiddleware  # Подключаем кастомное middleware
from communities.routing import websocket_urlpatterns

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": JWTAuthMiddleware(
        AuthMiddlewareStack(
            URLRouter(websocket_urlpatterns) # ИСПОЛЬЗУЕМ ИМПОРТИРОВАННЫЙ СПИСОК [User Query]
        ),
    ),
})
