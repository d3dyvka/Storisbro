from django.urls import path
from .views import (
    #CommunityModelAPIView,
    #StatusCommunitiesAPIView,
    #UserCommunityModelAPIView,
    #UserSettingCommunityModelAPIView,
    #PK_CommunityModelAPIView,
    #CommunitySettingAPIView,
    #UpdateCommunitySettingAPIView,
    #AvailableCommunitiesAPIView,
    #AddAvailableCommunitiesAPIView,
    get_user_groups,
    add_user_group,
    toggle_ad_slot
)
from .views import get_user_groups, add_user_group, vk_callback, get_count_user_groups

urlpatterns = [
    path('vk/callback/', vk_callback, name='vk_callback'),
    path('api/vk/groups/', get_user_groups, name='get_user_groups'),
    path('api/vk/add-group/', add_user_group, name='add_user_group'),
    #path('community/<int:community_id>/toggle_ad_slot/', toggle_ad_slot, name='toggle_ad_slot'),
    #path('communities/', CommunityModelAPIView.as_view(), name='community_list'),
    #path('communities/status/', StatusCommunitiesAPIView.as_view(), name='status_communities'),
    #path('user/<int:user>/communities/', UserCommunityModelAPIView.as_view(), name='user_communities'),
    #path('user/<int:user>/community/<int:pk>/', UserSettingCommunityModelAPIView.as_view(),
    #     name='user_community_detail'),
    #path('community/<int:pk>/', PK_CommunityModelAPIView.as_view(), name='community_detail'),
    #path('community/settings/', CommunitySettingAPIView.as_view(), name='community_settings'),
    #path('community/settings/<int:pk>/', UpdateCommunitySettingAPIView.as_view(), name='update_community_settings'),
    #path('available_communities/<int:user_id>/', AvailableCommunitiesAPIView.as_view(), name='available_communities'),
    #path('add_community/', AddAvailableCommunitiesAPIView.as_view(), name='add_available_community'),
    #path('prefetch_vk_auth_data', prefetch_vk_auth_data, name='prefetch_vk_auth_data'),
]
