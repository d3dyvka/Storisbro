from django.urls import path
#from .views import referral_view, register_referral, UserRegisterAPIView
from .views import UserRegisterAPIView, ReferralLinkAPIView
urlpatterns = [
    #path('referral/<int:referral_number>/', referral_view, name='referral_view'),
    #path('register_referral/', register_referral, name='register_referral'),
    path('api/register/', UserRegisterAPIView.as_view(), name='api_register'),
    path('referral-link/', ReferralLinkAPIView.as_view(), name='referral_link'),
]
