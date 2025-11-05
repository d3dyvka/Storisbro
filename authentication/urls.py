from django.urls import path, include
from django.contrib.auth import views as auth_views
from .views import Home, UserCreateAPIView, activate_account, ObtainTokenView, UserProfileAPIView, \
    password_change_code_func, confirm_code_change_password, SearchEmail, is_showed_instructions
from rest_framework_simplejwt.views import TokenRefreshView
from .tasks import email_change_code
from .views import CustomTokenRefreshView, TokenCheckView

app_name = 'authentication'

urlpatterns = [
    path('register/', UserCreateAPIView.as_view(), name='register'),
    path('login/', ObtainTokenView.as_view(), name='token_obtain_pair'),
    #path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('token/refresh/', CustomTokenRefreshView.as_view(), name='token_refresh'),
    path('token-check/', TokenCheckView.as_view(), name='token_refresh'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('activate/<int:user_id>/<str:confirmation_code>/', activate_account, name='activate_account'),
    #path('activate_login/<int:user_id>/<str:confirmation_code>/', activate_logged_in_with_new_device,
    #    name='activate_login'),
    path('password_change/<str:email>/', password_change_code_func),
    path('password_code_confirm/<str:email>/', confirm_code_change_password),
    path('profile/', UserProfileAPIView.as_view(), name='user_profile'),
    path('social-auth/', include('social_django.urls', namespace='social')),
    path('home/', Home.as_view(), name='home'),

    path('check_email/<str:email>/', SearchEmail.as_view()),
    path('api/show_instruction/', is_showed_instructions, name="show_instruction"),
    #path('change_email/<str:email>/', email_change_code_func),
    #path('change_email/<str:email>/<str:new_email>/<str:confirmation_code>/', change_email_func)
]
