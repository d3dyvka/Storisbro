from django.urls import path
from . import views

urlpatterns = [
    path('low_commission/<int:user_id>/', views.low_commission),
    path('add_link/<int:user_id>/', views.add_link),
    path('subscribe_storisbro/<int:user_id>/', views.subscribe_storisbro),
    path('check_links/<int:user_id>/', views.get_count_user_links),
]
