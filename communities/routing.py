from django.urls import re_path
from .consumers import AuthStatusConsumer

websocket_urlpatterns = [
    re_path(r'ws/auth_status/$', AuthStatusConsumer.as_asgi()),
]

print("websocket_urlpatterns:", websocket_urlpatterns)
