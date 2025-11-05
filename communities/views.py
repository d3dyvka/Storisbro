from django.shortcuts import render
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.contrib.auth.decorators import login_required
from django.utils.decorators import method_decorator
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken
from django.conf import settings
from authentication.models import User
from django.core.cache import cache
from rest_framework.throttling import UserRateThrottle
import urllib.parse
from .models import CommunityModel, Setting, CommunitySetting, StatusCommunities, CommunityStatus, VKGroupToken, Group, \
    UserGroup, PublishedAd, StoryViewStats, LinkedVKAccount
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
import requests
import logging
import base64
import hashlib
import os
import requests
import calendar
from django.db import transaction
from collections import defaultdict
from django.http import JsonResponse
from urllib.parse import urlencode
from django.utils.timezone import make_aware
import secrets
import json
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.utils.timezone import now, timedelta
from datetime import timedelta
from datetime import datetime, timezone, date
from dateutil.relativedelta import relativedelta
from django.db.models.functions import TruncDate, TruncMonth, TruncYear
from django.db.models import Sum, Count, Avg
import time
from .models import VKToken, UserGroup, Group, Community, Group, VideoCategory, CommunityStatus, GroupViewStats
from django.contrib.auth import get_user_model
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.authentication import SessionAuthentication
from django.http import JsonResponse
from django.utils.dateparse import parse_datetime
import urllib.parse
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)
User = get_user_model()
MOSCOW_TZ = timezone(timedelta(hours=3))
CACHE_TIMEOUT = 5 * 60


# Функция для создания сообщества и настройки статуса
def create_community(user, name, count_members, url):
    try:
        community = CommunityModel.objects.create(user=user, name=name, count_members=count_members, url=url)
        setting = Setting.objects.first()
        if setting:
            CommunitySetting.objects.create(community=community, status=setting)
        return community
    except Exception as e:
        return None


# функция логгирования для фронта
def save_logs(request):
    if request.method == 'POST':
        try:
            logger.debug("Received log request")  # Логируем, что функция вызывается
            log_data = json.loads(request.body)
            message = log_data.get('message')

            if message:
                logger.info(f"Frontend Log: {message}")
                return JsonResponse({'status': 'Log received successfully'}, status=200)
            else:
                logger.warning("No message provided in log request")  # Логируем отсутствие сообщения
                return JsonResponse({'error': 'No message provided'}, status=400)
        except json.JSONDecodeError:
            logger.error("Invalid JSON format")  # Логируем ошибку при парсинге
            return JsonResponse({'error': 'Invalid JSON format'}, status=400)
    else:
        logger.warning("Invalid request method for log")  # Логируем неверный метод запроса
        return JsonResponse({'error': 'Invalid request method'}, status=405)


def save_tokens(user, access_token, refresh_token, expires_in):
    """Сохраняет токены пользователя."""
    logger.debug(f"Attempting to save tokens for user: {user} (Authenticated: {user.is_authenticated})")
    logger.debug(f"Access Token: {access_token}, Refresh Token: {refresh_token}, Expires In: {expires_in} seconds")

    try:
        expires_at = now() + timedelta(seconds=expires_in) if expires_in is not None else None

        VKToken.objects.update_or_create(
            user=user,
            defaults={
                'access_token': access_token,
                'refresh_token': refresh_token,
                'expires_at': expires_at,
            }
        )
        logger.info(f"Tokens successfully saved for user: {user}. Expires at: {expires_at}")
    except Exception as e:
        logger.error(f"Error saving tokens for user {user}: {e}")
        raise


def fetch_vk_user_info(access_token):
    """Получает информацию о пользователе из VK API."""
    logger.debug(f"Fetching VK user info with access token: {access_token}")

    user_info_url = "https://id.vk.ru/oauth2/user_info"
    user_info_payload = {
        'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
        'access_token': access_token,
    }
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}

    try:
        response = requests.post(user_info_url, data=user_info_payload, headers=headers)
        logger.debug(f"VK User Info Response: {response.status_code} - {response.text}")

        if response.status_code != 200:
            logger.error(f"Error fetching VK user info: {response.json()}")
            raise Exception("Failed to fetch VK user info.")

        user_data = response.json().get('user', {})
        if not user_data:
            logger.error("Failed to retrieve VK user info.")
            raise Exception("Failed to retrieve VK user info.")

        logger.info(f"VK user info successfully fetched: {user_data}")
        return user_data
    except Exception as e:
        logger.error(f"Error fetching VK user info: {e}")
        raise


@csrf_exempt
@api_view(['GET', 'POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def linked_vk_callback(request):
    user = request.user
    logger.info("ЗАПРОС ПРИНЯТ ОТ linked_vak_callback")
    try:
        logger.debug(f"[LINKED VK CALLBACK] Called by user ID {getattr(user, 'id', None)}")

        code = request.GET.get("code") or request.data.get("code")
        code_verifier = request.GET.get("code_verifier") or request.data.get("code_verifier")
        device_id = request.GET.get("device_id") or request.data.get("device_id")

        logger.debug(
            f"[LINKED VK CALLBACK] Params: code={bool(code)}, code_verifier={bool(code_verifier)}, device_id={device_id}")

        if not code:
            logger.error("[LINKED VK CALLBACK] Missing code parameter.")
            return JsonResponse({'error': 'Missing code parameter.'}, status=400)

        token_url = "https://id.vk.ru/oauth2/auth"  # оставил ваш URL; если у вас другой — замените
        payload = {
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': settings.VK_LINKED_REDIRECT_URI,
            'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
            'client_secret': settings.SOCIAL_AUTH_VK_OAUTH2_SECRET,
        }
        # code_verifier / device_id опциональны — добавляем только если есть
        if code_verifier:
            payload['code_verifier'] = code_verifier
        if device_id:
            payload['device_id'] = device_id

        headers = {'Content-Type': 'application/x-www-form-urlencoded'}

        logger.debug("[LINKED VK CALLBACK] Sending token request to VK")
        response = requests.post(token_url, data=payload, headers=headers, timeout=10)
        logger.debug(f"[LINKED VK CALLBACK] VK response: {response.status_code} - {response.text}")

        if response.status_code != 200:
            logger.error(f"[LINKED VK CALLBACK] Failed to exchange code: {response.text}")
            return JsonResponse({'error': 'Failed to exchange code for tokens.'}, status=response.status_code)

        data = response.json()
        access_token = data.get('access_token')
        refresh_token = data.get('refresh_token')
        expires_in = data.get('expires_in', 86400)

        if not access_token:
            logger.error("[LINKED VK CALLBACK] access_token not present in VK response.")
            return JsonResponse({'error': 'Tokens not received from VK.'}, status=400)

        # Получаем инфо о пользователе ВК (в функции fetch_vk_user_info у вас уже есть логика)
        user_data = fetch_vk_user_info(access_token)
        # Поддерживаем варианты названий id
        vk_user_id = user_data.get('id') or user_data.get('user_id') or user_data.get('uid')

        if not vk_user_id:
            logger.error("[LINKED VK CALLBACK] VK user id not found in user info.")
            return JsonResponse({'error': 'Failed to retrieve VK user info.'}, status=400)

        # Проверка, не привязан ли такой VK к другому пользователю
        existing = LinkedVKAccount.objects.filter(vk_user_id=vk_user_id).exclude(user=user).first()
        if existing:
            logger.warning(f"[LINKED VK CALLBACK] VK account {vk_user_id} already linked to user {existing.user_id}.")
            return JsonResponse({'error': 'This VK account is already linked to another user.'}, status=400)

        # Сохраняем или обновляем LinkedVKAccount
        linked_acc, created = LinkedVKAccount.objects.update_or_create(
            user=user,
            vk_user_id=vk_user_id,
            defaults={
                'access_token': access_token,
                'refresh_token': refresh_token,
                'expires_at': now() + timedelta(seconds=expires_in) if expires_in else None,
                'first_name': user_data.get('first_name', ''),
                'last_name': user_data.get('last_name', ''),
                'avatar': user_data.get('avatar', '') or user_data.get('photo_200', ''),
            }
        )
        logger.info(
            f"[LINKED VK CALLBACK] LinkedVKAccount {'created' if created else 'updated'} for user {user.id} vk_user_id={vk_user_id}")

        try:
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f"user_{user.id}",
                {
                    "type": "vk_linked_auth",
                    "authenticated": True,
                    "vk_user_id": vk_user_id,
                }
            )
        except Exception as e:
            logger.exception("[LINKED VK CALLBACK] Channel layer error")

        return JsonResponse({
            'status': 'success',
            'message': 'Linked VK account saved.',
            'linked_account_id': linked_acc.id,
            'vk_user_id': vk_user_id
        }, status=200)

    except Exception as e:
        logger.exception("[LINKED VK CALLBACK] Unexpected error")
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_available_vk_groups(request):
    linked_account_id = request.query_params.get('linked_account_id')

    try:
        if linked_account_id:
            account = LinkedVKAccount.objects.get(user=request.user, id=linked_account_id)
            access_token = account.access_token
        else:
            vk_token = VKToken.objects.get(user=request.user)
            access_token = vk_token.access_token
    except (LinkedVKAccount.DoesNotExist, VKToken.DoesNotExist):
        return Response({"error": "Account not found"}, status=404)

    try:
        response = requests.get(
            'https://api.vk.com/method/groups.get',
            params={
                'access_token': access_token,
                'filter': 'admin',
                'extended': 1,
                'v': VK_API_VERSION,
            }
        )
        data = response.json()
        if 'response' not in data:
            raise Exception(data.get('error', 'Unknown error'))

        groups = data['response']['items']
        # Фильтровать уже добавленные
        existing_group_ids = Group.objects.filter(vk_group_id__in=[g['id'] for g in groups]).values_list('vk_group_id',
                                                                                                         flat=True)
        available_groups = [g for g in groups if g['id'] not in existing_group_ids]

        return Response({'groups': available_groups})

    except Exception as e:
        logger.error(f"Error fetching available groups: {e}")
        return Response({"error": str(e)}, status=500)


def update_vk_user_profile(user, user_data, device_id=None):
    """Обновляет профиль пользователя на основе данных ВКонтакте."""
    logger.debug(f"Updating user profile for user: {user}. Data from VK: {user_data}")

    try:
        user.vk_user_id = user_data.get('user_id', user.vk_user_id)
        user.first_name = user_data.get('first_name', user.first_name)
        user.last_name = user_data.get('last_name', user.last_name)
        user.avatar = user_data.get('avatar', user.avatar)
        user.sex = user_data.get('sex', user.sex)

        if device_id:
            user.device_id = device_id

        raw_birthday = user_data.get('birthday')
        if raw_birthday:
            try:
                user.birthday = datetime.strptime(raw_birthday, '%d.%m.%Y').date()
            except ValueError:
                logger.warning(f"Invalid birthday format: {raw_birthday}")

        user.save()
        logger.info(f"User profile successfully updated: {user}")
    except Exception as e:
        logger.error(f"Error updating user profile for user {user}: {e}")
        raise


@csrf_exempt
@api_view(['GET', 'POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def vk_callback(request):
    """Получение токенов пользователя от ВК"""
    user = request.user

    try:
        logger.debug(f"[VK CALLBACK] Called by user ID {user.id}")

        code = request.GET.get("code")
        code_verifier = request.GET.get("code_verifier")
        device_id = request.GET.get("device_id")
        logger.debug(f"[VK CALLBACK] Params: code={code}, code_verifier={code_verifier}, device_id={device_id}")

        if not code or not code_verifier:
            logger.error("[VK CALLBACK] Missing code or code_verifier.")
            return JsonResponse({'error': 'Missing required parameters.'}, status=400)

        logger.info(f"[VK CALLBACK] Authenticated user: id={user.id}, email={user.email}")

        token_url = "https://id.vk.ru/oauth2/auth"
        payload = {
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': 'https://storisbro.com/accounts/vk/login/callback/',
            'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
            'client_secret': settings.SOCIAL_AUTH_VK_OAUTH2_SECRET,
            'code_verifier': code_verifier,
            'device_id': device_id,
        }
        headers = {'Content-Type': 'application/x-www-form-urlencoded'}

        logger.debug(f"[VK CALLBACK] Sending token request to VK")
        response = requests.post(token_url, data=payload, headers=headers)
        logger.debug(f"[VK CALLBACK] VK response: {response.status_code} - {response.text}")

        if response.status_code != 200:
            logger.error(f"[VK CALLBACK] Failed to exchange code: {response.text}")
            return JsonResponse({'error': 'Failed to exchange code for tokens.'}, status=response.status_code)

        data = response.json()
        access_token = data.get('access_token')
        refresh_token = data.get('refresh_token')
        expires_in = data.get('expires_in', 86400)

        logger.debug(
            f"[VK CALLBACK] Received tokens: access_token={bool(access_token)}, refresh_token={bool(refresh_token)}, expires_in={expires_in}")

        if not access_token or not refresh_token:
            logger.error("[VK CALLBACK] Missing tokens in VK response.")
            return JsonResponse({'error': 'Tokens not received from VK.'}, status=400)

        user_data = fetch_vk_user_info(access_token)
        vk_user_id = user_data.get('user_id')
        logger.debug(f"[VK CALLBACK] VK user ID: {vk_user_id}")

        if not vk_user_id:
            logger.error("[VK CALLBACK] VK user ID not found.")
            return JsonResponse({'error': 'Failed to retrieve VK user info.'}, status=400)

        existing_user = User.objects.filter(vk_user_id=vk_user_id).exclude(id=user.id).first()
        if existing_user:
            logger.warning(f"[VK CALLBACK] VK account {vk_user_id} already linked to user {existing_user.id}.")
            return JsonResponse({'error': 'This VK account is already linked to another user.'}, status=400)

        logger.debug(f"[VK CALLBACK] Updating user profile from VK data.")
        update_vk_user_profile(user, user_data, device_id)

        logger.debug(f"[VK CALLBACK] Saving VK tokens.")
        update_vk_tokens(user, access_token, refresh_token, expires_in)

        logger.info(f"[VK CALLBACK] VK account linked for user {user.id}")

        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"user_{user.id}",
            {
                "type": "vk_auth",
                "authenticated": True,
                "vk_user_id": vk_user_id,
            }
        )

        return JsonResponse({
            'status': 'success',
            'message': 'VK account linked successfully. Please authorize groups.',
        })

    except Exception as e:
        logger.exception("[VK CALLBACK] Unexpected error")
        return JsonResponse({'error': str(e)}, status=500)


def update_vk_tokens(user, access_token, refresh_token, expires_in):
    """Обновляет access_token и refresh_token в БД. Не сохраняет пустые токены."""
    try:
        if not access_token or not refresh_token:
            logger.error(f"Попытка сохранить пустые токены для пользователя {user.id}. Пропускаем обновление.")
            return

        logger.debug(f"User in update_vk_tokens: id={user.id}, email={user.email}")
        vk_token, created = VKToken.objects.get_or_create(user=user)
        logger.debug(f"{'Создан новый' if created else 'Обновляется существующий'} VKToken для user {user.id}")

        logger.debug(f"Обновление токенов: старый refresh_token={vk_token.refresh_token}, новый={refresh_token}")

        vk_token.access_token = access_token
        vk_token.refresh_token = refresh_token

        if expires_in is not None:
            vk_token.expires_at = now() + timedelta(seconds=expires_in)
        else:
            logger.warning(f"Expires_in is None для user {user.id}, expires_at не обновляется")

        vk_token.save()
        logger.debug(f"Токены сохранены: expires_at={vk_token.expires_at}")
        logger.info(f"VK токены обновлены для пользователя {user.id}")

    except Exception as e:
        logger.error(f"Ошибка при обновлении VK токенов для пользователя {user.id}: {e}")
        raise


@api_view(['GET'])
@authentication_classes([SessionAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def get_valid_token_view(request):
    """API-эндпоинт для получения валидного access_token."""
    logger.debug(f"request.user: {request.user}, type: {type(request.user)}")

    if not hasattr(request, 'user') or not isinstance(request.user, User):
        logger.error(f"Invalid user instance: {request.user}")
        return JsonResponse({'error': 'Invalid user instance.'}, status=400)

    user = request.user
    device_id = getattr(user, 'device_id', None)

    if not device_id:
        logger.error(f"Device ID not found для пользователя {user}.")
        return JsonResponse({'error': 'Device ID not found.'}, status=400)

    token = get_valid_access_token(user, device_id)

    if not token:
        logger.error(f"Не удалось получить валидный access_token для пользователя {user}.")
        return JsonResponse({'error': 'Valid VK access token not found.'}, status=401)

    return JsonResponse({'valid_token': token})


def get_valid_access_token(user, device_id=None):
    """Получает валидный access_token для пользователя, обновляя его при необходимости."""
    logger.debug(f"get_valid_access_token called with user={user} (type: {type(user)})")

    if not isinstance(user, User):
        logger.error(f"Invalid user instance: {user} (type: {type(user)})")
        return None

    try:
        with transaction.atomic():
            # Блокируем запись VKToken для пользователя, чтобы исключить параллельное обновление
            vk_token = VKToken.objects.select_for_update().filter(user=user).first()
            if not vk_token:
                logger.warning(f"VKToken для пользователя {user} отсутствует.")
                return None

            if not vk_token.refresh_token:
                logger.error(f"У VKToken пользователя {user.id} отсутствует refresh_token. Удаляем токен.")
                vk_token.delete()
                return None

            device_id = device_id or getattr(user, 'device_id', None)
            if not device_id:
                logger.error(f"Device ID не найден для пользователя {user}.")
                return None

            if vk_token.expires_at > now():
                # Токен ещё валиден, возвращаем его
                return vk_token.access_token

            logger.info(f"Access token для пользователя {user.id} истек. Пытаемся обновить...")

            token_url = "https://id.vk.ru/oauth2/auth"
            payload = {
                'grant_type': 'refresh_token',
                'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
                'client_secret': settings.SOCIAL_AUTH_VK_OAUTH2_SECRET,
                'refresh_token': vk_token.refresh_token,
                'device_id': device_id,
            }
            headers = {'Content-Type': 'application/x-www-form-urlencoded'}

            try:
                logger.debug(f"Запрос обновления токена: POST {token_url} payload={payload}")
                response = requests.post(token_url, data=payload, headers=headers)
                logger.debug(f"Ответ VK: {response.status_code} - {response.text}")

                if response.status_code == 200:
                    data = response.json()
                    new_access_token = data.get('access_token')
                    new_refresh_token = data.get('refresh_token')
                    expires_in = data.get('expires_in', 86400)

                    if new_access_token and new_refresh_token:
                        # Вызов функции обновления токенов внутри транзакции
                        update_vk_tokens(user, new_access_token, new_refresh_token, expires_in)
                        return new_access_token
                    else:
                        logger.error(f"VK не вернул токены. Удаляем невалидный VKToken пользователя {user.id}")
                        vk_token.delete()
                        return None
                else:
                    logger.error(f"Ошибка от VK: {response.text}. Удаляем VKToken пользователя {user.id}")
                    vk_token.delete()
                    return None

            except Exception as e:
                logger.exception(f"Ошибка при обновлении токена: {e}. Удаляем VKToken пользователя {user.id}")
                vk_token.delete()
                return None

    except Exception as e:
        logger.exception(f"Ошибка при получении токена для пользователя {user.id}: {e}")
        return None


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([UserRateThrottle])
def get_user_groups(request):
    logger.info(f"Fetching VK groups for user {request.user.id}")
    cache_key = f"vk_groups_{request.user.id}"

    # Пытаемся взять из кеша
    cached = cache.get(cache_key)
    if cached is not None:
        return JsonResponse({'groups': cached})

    device_id = request.GET.get("device_id") or getattr(request.user, 'device_id', None)
    # device_id = getattr(request.user, 'device_id', None)
    if not device_id:
        logger.error("Missing device_id parameter.")
        return JsonResponse({'error': 'Missing device_id parameter.'}, status=400)

    access_token = get_valid_access_token(request.user, device_id)
    if not access_token:
        logger.warning(f"Отсутствует access_token для пользователя {request.user.id}")
        return JsonResponse({'error': 'VKToken not found or expired. Please authenticate again.'}, status=400)

    response = requests.get(
        "https://api.vk.ru/method/groups.get",
        params={
            'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
            'access_token': access_token,
            'v': '5.199',
            'filter': 'admin',  # 'moder'
            'extended': 1,
            'fields': 'name,screen_name,photo_200',
        },
        timeout=2
    )

    if response.status_code != 200:
        logger.error(f"Failed to fetch groups: {response.text}")
        return JsonResponse({'error': 'Failed to fetch groups from VK.'}, status=response.status_code)

    data = response.json()
    if 'error' in data:
        logger.error(f"VK API returned error: {data['error']}")
        return JsonResponse({'error': data['error'].get('error_msg', 'Unknown error')}, status=400)

    groups = data.get('response', {}).get('items', [])
    processed_groups = [{
        'id': group.get('id'),
        'name': group.get('name'),
        'image': group.get('photo_200'),
        'link': f"https://vk.ru/{group.get('screen_name')}",
    } for group in groups]
    cache.set(cache_key, processed_groups, CACHE_TIMEOUT)

    return JsonResponse({'groups': processed_groups})


def build_vk_groups_auth_url(user_id: int, valid_groups: list) -> str:
    """Формирует ссылку для авторизации администрируемых сообществ ВК"""
    group_ids_str = ','.join(str(group['id']) for group in valid_groups)
    logger.debug(f"[VK AUTH URL] Group IDs for auth: {group_ids_str}")

    params_auth = {
        'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
        'display': 'page',
        'redirect_uri': 'https://storisbro.com/accounts/vk/groups/callback/',
        'scope': 'stories,manage',
        'response_type': 'code',
        'v': '5.199',
        'group_ids': group_ids_str,
        'state': str(user_id),
    }
    return "https://oauth.vk.ru/authorize?" + urllib.parse.urlencode(params_auth)


@csrf_exempt
@api_view(['GET'])
def vk_groups_callback(request):
    code = request.GET.get('code')
    state = request.GET.get('state')

    if not code or not state:
        return JsonResponse({'error': 'Missing code or state parameter.'}, status=400)

    try:
        user = User.objects.get(id=int(state))
    except User.DoesNotExist:
        return JsonResponse({'error': 'Invalid user in state.'}, status=400)

    token_url = "https://oauth.vk.ru/access_token"
    params = {
        'client_id': settings.SOCIAL_AUTH_VK_OAUTH2_KEY,
        'client_secret': settings.SOCIAL_AUTH_VK_OAUTH2_SECRET,
        'redirect_uri': 'https://storisbro.com/accounts/vk/groups/callback/',
        'code': code,
    }

    response = requests.get(token_url, params=params)
    if response.status_code != 200:
        logger.warning(f"[VK CALLBACK] Bad status from VK: {response.status_code}")
        return redirect(
            f"https://storisbro.com/publics?error={urllib.parse.quote('Ошибка при получении токенов от ВК')}")

    data = response.json()

    if 'error' in data:
        error_desc = data.get('error_description', 'Неизвестная ошибка от ВК')
        logger.warning(f"[VK CALLBACK] VK returned error: {data.get('error')} — {error_desc}")
        return redirect(f"https://storisbro.com/publics?error={urllib.parse.quote(error_desc)}")

    groups = data.get('groups')
    if not groups:
        logger.warning("[VK CALLBACK] No groups found in VK token response.")
        return redirect(
            f"https://storisbro.com/publics?error={urllib.parse.quote('ВК не вернул список групп. Убедитесь, что вы дали доступ к нужным пабликам.')}")

    cache_key = f"vk_selected_groups_user_{user.id}"
    selected_groups = cache.get(cache_key, [])

    saved_groups = []
    for group in groups:
        group_id = group.get('group_id')
        access_token = group.get('access_token')

        if not access_token or not group_id:
            continue

        matched = next((g for g in selected_groups if int(g['id']) == group_id), None)
        if not matched:
            continue

        VKGroupToken.objects.update_or_create(
            user=user,
            group_id=group_id,
            defaults={'access_token': access_token, 'expires_at': None}
        )

        group_obj, _ = Group.objects.get_or_create(
            vk_group_id=group_id,
            defaults={'name': matched['name'], 'photo': matched['photo'], 'added_via_vk_user_id': user.vk_user_id}
        )
        UserGroup.objects.get_or_create(user=user, group=group_obj)

        members_count = None
        try:
            vk_info_resp = requests.get(
                "https://api.vk.ru/method/groups.getById",
                params={
                    'group_id': group_id,
                    'fields': 'members_count',
                    'access_token': access_token,
                    'v': '5.199'
                },
                timeout=5
            )
            if vk_info_resp.status_code == 200:
                vk_info_json = vk_info_resp.json()
                if 'response' in vk_info_json and isinstance(vk_info_json['response'], list) and len(
                        vk_info_json['response']) > 0:
                    members_count = vk_info_json['response'][0].get('members_count')
        except Exception as e:
            logger.info(f"[VK CALLBACK] Не удалось получить members_count для group {group_id}: {e}")
            members_count = None
        referral_uid = user.UID
        referral_link = f"https://storisbro.com/?_ref={referral_uid}"
        commynity_url = f"https://vk.ru/club{group_id}"
        try:
            community, created_community = CommunityModel.objects.get_or_create(
                user=user,
                url=commynity_url,
                defaults={
                    'name': matched.get('name', ''),
                    'count_members': members_count,
                    'status_commission': False,
                    'url_commission': referral_link,
                    'group_id': group_id,
                }
            )
            if created_community:
                try:
                    setting = Setting.objects.first()
                    if setting:
                        CommunitySetting.objects.get_or_create(community=community, status=setting)
                except Exception as e:
                    logger.exception(f"[VK CALLBACK] Error creating CommunitySetting for community {community.id}: {e}")

                logger.info(
                    f"[VK CALLBACK] Created CommunityModel (id={community.id}) for user {user.id}, group {group_id}")
            else:
                updated = False
                if community.count_members != members_count:
                    community.count_members = members_count
                    updated = True
                if community.name != matched.get('name', ''):
                    community.name = matched.get('name', '')
                    updated = True
                if community.url_commission != referral_link:
                    community.url_commission = referral_link
                    updated = True
                if updated:
                    try:
                        community.save(update_fields=['count_members', 'name', 'url_commission'])
                        logger.info(f"[VK CALLBACK] Updated CommunityModel (id={community.id}) for user {user.id}")
                    except Exception as e:
                        logger.exception(f"[VK CALLBACK] Error updating CommunityModel (id={community.id}): {e}")

        except Exception as e:
            logger.exception(
                f"[VK CALLBACK] Error creating/updating CommunityModel for user {user.id}, group {group_id}: {e}")

        saved_groups.append(group_id)

    cache.delete(cache_key)

    if not saved_groups:
        logger.warning("[VK CALLBACK] Пользователь не дал доступ ни к одной из выбранных групп.")
        return redirect(
            f"https://storisbro.com/publics?error={urllib.parse.quote('Не удалось подключить ни одну из выбранных групп. Проверьте, что вы администратор и дали нужные разрешения.')}")

    return redirect('https://storisbro.com/publics')


# views.py

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_user_group(request):
    selected_publics = request.data.get('selectedPublics')
    linked_account_id = request.data.get('linked_account_id')  # Это поле остается на верхнем уровне
    user = request.user

    # 2. Проверяем, что нам действительно пришел список
    if not selected_publics or not isinstance(selected_publics, list):
        logger.warning(f"[ADD GROUP BATCH] FAILED: 'selectedPublics' is not a list or is missing for user {user.id}.")
        return Response({"error": "Request body must contain a 'selectedPublics' array."}, status=400)

    logger.info(
        f"[ADD GROUP BATCH] Request for user {user.id} with {len(selected_publics)} groups. Linked Account ID: {linked_account_id}")

    # 3. Определяем, от имени какого VK аккаунта добавляем группы
    try:
        vk_user_id_int = None
        if linked_account_id:
            linked_acc = LinkedVKAccount.objects.get(user=user, id=linked_account_id)
            vk_user_id_int = int(linked_acc.vk_user_id)
        else:
            main_vk_id = getattr(user, "vk_user_id", None)
            if not main_vk_id:
                logger.warning(f"[ADD GROUP BATCH] FAILED: Main user account {user.id} does not have a vk_user_id.")
                return Response({"error": "Main user has no vk_user_id. Add a VK account or set vk_user_id on user."},
                                status=400)
            vk_user_id_int = int(main_vk_id)
    except LinkedVKAccount.DoesNotExist:
        return Response({"error": f"linked_account_id {linked_account_id} not found for this user"}, status=400)
    except (TypeError, ValueError) as e:
        logger.error(f"[ADD GROUP BATCH] Error converting vk_user_id: {e}")
        return Response({"error": "User or linked account has an invalid VK user ID format."}, status=400)

    valid_groups = []
    for public in selected_publics:
        if isinstance(public, dict) and public.get('id') and public.get('name') and public.get('image'):
            valid_groups.append({
                'id': public['id'],
                'name': public['name'],
                'photo': public['image'],
            })
        else:
            logger.warning(f"[ADD GROUP BATCH] Invalid public structure detected: {public}")
    logger.info(f"valid_groups")
    if not valid_groups:
        logger.warning(f"[ADD GROUP BATCH] FAILED: No valid groups found in 'selectedPublics' for user {user.id}.")
        return Response({"error": "No valid groups selected."}, status=400)

    # 5. Сохраняем выбранные группы в кэше, чтобы они были доступны в vk_groups_callback
    cache_key = f"vk_selected_groups_user_{user.id}"
    cache.set(cache_key, valid_groups,
              CACHE_TIMEOUT)  # CACHE_TIMEOUT должен быть определен где-то в настройках/константах

    logger.info(f"[ADD GROUP BATCH] Saved {len(valid_groups)} groups to cache key: {cache_key}")

    auth_url = build_vk_groups_auth_url(request.user.id, valid_groups)

    logger.info(f"[ADD GROUP BATCH] SUCCESS: Generated auth URL for user {user.id}")

    return JsonResponse({'status': 'success', 'auth_url': auth_url})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def selected_groups(request):
    try:
        logger.info(f"Получен запрос списка групп для пользователя {request.user.id}.")

        user_groups = UserGroup.objects.filter(user=request.user)

        groups_data = []
        for user_group in user_groups:
            added_via = user_group.group.added_via_vk_user_id
            groups_data.append({
                'group_id': user_group.group.vk_group_id,
                'name': user_group.group.name,
                'photo': user_group.group.photo,
                'date_added': user_group.date_added.isoformat(),
                'link': f"https://vk.ru/club{user_group.group.vk_group_id}",
                'added_via_vk_user_id': user_group.group.added_via_vk_user_id  # число или None
            })

        return JsonResponse({'groups': groups_data}, status=200)

    except Exception as e:
        logger.exception("Произошла ошибка при получении списка групп.")
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def group_details(request):
    """Возвращает детали выбранной группы, связанной с пользователем."""
    try:
        group_id = request.GET.get("group_id")

        if not group_id:
            logger.error("Missing required parameter: group_id.")
            return JsonResponse({'error': 'Missing required parameter: group_id.'}, status=400)

        try:
            user_group = UserGroup.objects.select_related('group').get(
                user=request.user,
                group__vk_group_id=group_id
            )
            group = user_group.group
        except UserGroup.DoesNotExist:
            logger.error(f"Group {group_id} is not linked to user {request.user.id}.")
            return JsonResponse({'error': 'Group not linked to the user.'}, status=400)

        group_details = {
            'group_id': group.vk_group_id,
            'name': group.name,
            'photo': group.photo,
            'date_added': user_group.date_added.isoformat(),
            'link': f"https://vk.ru/club{group.vk_group_id}",
        }

        logger.debug(f"Group details response: {group_details}")
        return JsonResponse({'group': group_details}, status=200)

    except Exception as e:
        logger.exception("Произошла ошибка при получении деталей группы.")
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def check_auth_status(request):
    """
    Проверяет статус авторизации пользователя.
    """
    # Логируем заголовки запроса для проверки токена
    logger.debug(f"Request headers: {request.headers}")

    # Проверяем, если токен в запросе
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        logger.warning("No Authorization header found.")
    else:
        logger.debug(f"Authorization header: {auth_header}")

    # Логируем информацию о пользователе
    if request.user.is_authenticated:
        logger.debug(
            f"Authenticated user: ID={request.user.id}, Email={request.user.email}, vk_user_id={request.user.vk_user_id}")
    else:
        logger.warning("User is not authenticated.")

    # Проверяем наличие vk_user_id
    is_authenticated = True if request.user.vk_user_id else False

    # Формируем ответ
    response_data = {'authenticated': is_authenticated, 'vk_user_id': request.user.vk_user_id}
    logger.debug(f"Response data to be sent to frontend: {response_data}")

    return JsonResponse(response_data)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def community_switch_view(request, community_id):
    """
    Включены или выключены публикация
    """
    try:
        group = Group.objects.get(vk_group_id=community_id)
        status, _ = CommunityStatus.objects.get_or_create(
            group=group,
            defaults={"is_enabled": True, "current_source": "МЦА"}
        )
    except Group.DoesNotExist:
        return JsonResponse({"error": "Group not found"}, status=404)

    if request.method == "GET":
        return JsonResponse({'status': 1 if status.is_enabled else 0})

    if request.method == "POST":
        try:
            data = json.loads(request.body)
            status_value = data.get("status")
            if status_value is None:
                return JsonResponse({'error': 'Missing status'}, status=400)

            status.is_enabled = bool(status_value)
            status.save()

            logger.info(
                f"[COMMUNITY] Публикация для группы {community_id} {'включена' if status.is_enabled else 'отключена'}.")

            # Удаляем ручной вызов Celery-задачи — она будет запущена автоматически по расписанию
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def community_status_view(request, community_id):
    """
    Тип публикации
    """
    logger.info(f"Получен запрос для community_id: {community_id}")
    try:
        logger.info(f"Поиск группы с vk_group_id: {community_id}")
        group = Group.objects.get(vk_group_id=community_id)
        logger.info(f"Группа найдена: {group.vk_group_id}")

        logger.info("Проверка или создание CommunityStatus для группы")
        status, created = CommunityStatus.objects.get_or_create(
            group=group,
            defaults={"is_enabled": True, "current_source": "МЦА"}
        )
        if created:
            logger.info("Новый CommunityStatus был создан")
        else:
            logger.info("Существующий CommunityStatus был получен")

        logger.info(f"Текущий метод запроса: {request.method}")
        if request.method == "GET":
            logger.info(f"Обработка GET-запроса. Возвращаем текущий источник: {status.current_source}")
            return JsonResponse({'status': status.current_source})

        # POST
        logger.info("Обработка POST-запроса")
        data = json.loads(request.body)
        logger.info(f"Данные из тела запроса: {data}")
        switch = data.get("status")
        logger.info(f"Получен статус 'switch': {switch}")
        logger.info(f"[ТЕКУЩИЙ СТАТУС] {status.current_source}")

        if switch not in ["МЦА", "ЖЦА", "СЦА", "NO"]:
            logger.info(f"Получен недействительный источник: {switch}. Возвращаем ошибку 400")
            return JsonResponse({'error': 'Invalid source'}, status=400)

        logger.info(f"Обновление current_source на: {switch}")
        status.current_source = switch
        status.save()
        logger.info("Статус успешно сохранён")
        return JsonResponse({'success': True})
    except Group.DoesNotExist:
        logger.warning(f"Группа с vk_group_id: {community_id} не найдена. Возвращаем ошибку 404")
        return JsonResponse({'error': 'Group not found'}, status=404)
    except Exception as e:
        logger.error(f"Произошла непредвиденная ошибка: {str(e)}", exc_info=True)
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET", "POST"])
# Функция для настройки публикаций рекламных креативов
def toggle_ad_slot(request, community_id):
    try:
        group = Group.objects.get(vk_group_id=community_id)
    except Group.DoesNotExist:
        return JsonResponse({"error": "Group not found"}, status=404)
    if request.method == "GET":
        logger.info("[TOGGLE_AD_GET] Зашли в GET")
        slot = request.GET.get("slot")
        logger.info(f"[TOGGLE_AD_GET] Получили slot - {slot}")
        if slot not in ("morning", "day", "evening"):
            return JsonResponse({"error": "Invalid slot"}, status=400)
        try:
            status = CommunityStatus.objects.get(group=group)
            logger.info(f"[TOGGLE_AD_GET] Получили status - {status}")
        except CommunityStatus.DoesNotExist:
            return JsonResponse({f"ad_{slot}_enabled": False})

        field_name = f"ad_{slot}_enabled"
        is_enabled = getattr(status, field_name, False)
        logger.info(f"[TOGGLE_AD_GET] Все гуд отправили ответ - {is_enabled}")

        return JsonResponse({"slot": slot, "enabled": is_enabled})
    elif request.method == "POST":
        logger.info("[TOGGLE_AD] попали в POST")
        try:
            data = json.loads(request.body)
            slot = data.get("slot")
            is_enabled = bool(data.get("enabled"))
            logger.info(f"[TOGGLE_AD] Получили json {slot}, {is_enabled}")
        except (KeyError, ValueError, TypeError):
            return JsonResponse({"error": "Bad payload"}, status=400)
        field = f"ad_{slot}_enabled"
        if slot not in ("morning", "day", "evening") or not hasattr(CommunityStatus, field):
            return JsonResponse({"error": "Invalid slot"}, status=400)

        status, _ = CommunityStatus.objects.get_or_create(
            group=group,
            defaults={"is_enabled": True,
                      "current_source": "МЦА",
                      "ad_morning_enabled": True,
                      "ad_day_enabled": True,
                      "ad_evening_enabled": True})

        setattr(status, field, is_enabled)
        status.save(update_fields=[field])
        logger.info(f"[TOGGLE_AD] Set {field}={is_enabled} for group {community_id}")
        return JsonResponse({"success": True, field: is_enabled})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def get_group_stats(request):
    """
    Количество просмотров
    """
    logger.info("[GET_GROUP_STATS] Начало обработки запроса")

    group_id = request.GET.get('group_id')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    interval = request.GET.get('interval', 'day')  # day, month, year

    logger.debug(
        f"[GET_GROUP_STATS] Получены параметры: group_id={group_id}, date_from={date_from}, date_to={date_to}, interval={interval}")

    if not group_id or not date_from or not date_to:
        logger.warning("[GET_GROUP_STATS] Не переданы обязательные параметры")
        return JsonResponse({'error': 'Необходимо передать group_id, date_from и date_to'}, status=400)

    def parse_date(raw):
        if raw.isdigit():
            return datetime.utcfromtimestamp(int(raw))
        dt = parse_datetime(raw)
        if dt:
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        raise ValueError(f"Неподтвержденый формат даты:{raw}")

    try:
        dt_from = parse_date(date_from)
        dt_to = parse_date(date_to)
        logger.debug(f"[GET_GROUP_STATS] Преобразованные даты: dt_from={dt_from}, dt_to={dt_to}")
    except ValueError as e:
        logger.error(f"[GET_GROUP_STATS] Ошибка парсинга даты {e}")
        return JsonResponse({'error': str(e)}, status=400)

    try:
        group_token = VKGroupToken.objects.get(group_id=group_id)
        access_token = group_token.access_token
        logger.debug(f"[GET_GROUP_STATS] Найден токен группы для group_id={group_id}")
    except VKGroupToken.DoesNotExist:
        logger.error(f"[GET_GROUP_STATS] Токен группы с group_id={group_id} не найден")
        return JsonResponse(
            {'error': f'Токен группы с group_id={group_id} не найден. Требуется повторная авторизация.'}, status=400)

    published_ads = PublishedAd.objects.filter(
        group__vk_group_id=group_id,
        published_at__range=(dt_from, dt_to)
    ).exclude(story_id__isnull=True, story_owner_id__isnull=True)

    logger.info(f"[GET_GROUP_STATS] Найдено {published_ads.count()} опубликованных историй для анализа")

    stats_by_period = defaultdict(int)

    for ad in published_ads:
        logger.debug(f"[GET_GROUP_STATS] Обработка ad_key={ad.ad_key}, story_id={ad.story_id}")
        params = {
            "owner_id": ad.story_owner_id,
            "story_id": ad.story_id,
            "access_token": access_token,
            "v": "5.199"
        }

        try:
            response = requests.get("https://api.vk.ru/method/stories.getStats", params=params)
            json_data = response.json()
            logger.debug(f"[GET_GROUP_STATS] Ответ VK API для ad_key={ad.ad_key}: {json_data}")
            stat_data = json_data.get("response", {})
        except Exception as e:
            logger.error(f"[GET_GROUP_STATS] Ошибка при получении статистики истории: {e}")
            continue

        views = 0
        views_data = stat_data.get("views")
        if views_data and isinstance(views_data, dict):
            views = views_data.get("count", 0)

        if interval == "day":
            period_key = ad.published_at.strftime("%Y-%m-%d")
        elif interval == "month":
            period_key = ad.published_at.strftime("%Y-%m")
        elif interval == "year":
            period_key = ad.published_at.strftime("%Y")
        else:
            logger.warning(f"[GET_GROUP_STATS] Неверное значение interval: {interval}")
            return JsonResponse({'error': 'interval должен быть day, month или year'}, status=400)
        try:
            group_stats = GroupViewStats.objects.get(group_id=group_id, date=ad.published_at.date())
            rank = group_stats.rank
        except Exception as e:
            rank = 0
        stats_by_period[period_key] += (rank, views)

    # --- Заполняем пропущенные периоды с нулями ---
    def daterange_days(start_date, end_date):
        for n in range(int((end_date - start_date).days) + 1):
            yield start_date + timedelta(n)

    def daterange_months(start_date, end_date):
        current = start_date.replace(day=1)
        while current <= end_date:
            yield current
            # переход к следующему месяцу
            if current.month == 12:
                current = current.replace(year=current.year + 1, month=1)
            else:
                current = current.replace(month=current.month + 1)

    def daterange_years(start_date, end_date):
        current = start_date.replace(month=1, day=1)
        while current <= end_date:
            yield current
            current = current.replace(year=current.year + 1)

    if interval == "day":
        for single_date in daterange_days(dt_from, dt_to):
            key = single_date.strftime("%Y-%m-%d")
            if key not in stats_by_period:
                stats_by_period[key] = 0

    elif interval == "month":
        for single_date in daterange_months(dt_from, dt_to):
            key = single_date.strftime("%Y-%m")
            if key not in stats_by_period:
                stats_by_period[key] = 0

    elif interval == "year":
        for single_date in daterange_years(dt_from, dt_to):
            key = single_date.strftime("%Y")
            if key not in stats_by_period:
                stats_by_period[key] = 0

    logger.info("[GET_GROUP_STATS] Завершена обработка запроса")
    return JsonResponse({"results": dict(stats_by_period)})

def get_time_segment(dt):
    hour = dt.hour
    if 5 <= hour < 12:
        return "утро"
    elif 12 <= hour < 18:
        return "день"
    else:
        return "вечер"


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def get_count_user_groups(request):
    user = request.user

    # Берём vk_user_id из пользователя
    vk_user_id_raw = getattr(user, "vk_user_id", None)
    logger.debug("get_count_user_groups: user=%s vk_user_id=%r", getattr(user, "email", user.id), vk_user_id_raw)

    if not vk_user_id_raw:
        # Если у пользователя нет vk_user_id — возвращаем 0
        logger.info("get_count_user_groups: у пользователя нет vk_user_id, возвращаю 0")
        return JsonResponse({"count": 0})

    # Попытка привести к int (безопаснее для сравнения с bigint)
    try:
        vk_user_id_int = int(vk_user_id_raw)
    except (ValueError, TypeError):
        logger.warning("get_count_user_groups: vk_user_id (%r) не является числом, возвращаю 0", vk_user_id_raw)
        return JsonResponse({"count": 0})

    # Собственно подсчёт
    try:
        count = Group.objects.filter(added_via_vk_user_id=vk_user_id_int).count()
        logger.info("get_count_user_groups: найдено %d групп для vk_user_id=%d", count, vk_user_id_int)
    except Exception as e:
        logger.exception("get_count_user_groups: ошибка при подсчёте групп: %s", e)
        return JsonResponse({"count": 0}, status=500)

    return JsonResponse({"count": count})


@api_view(['GET'])
def get_vk_story_stats(request):
    """
    Для гугл таблицы
    """
    start_str = request.GET.get('start')
    end_str = request.GET.get('end')
    time_segment_filter = request.GET.get('time_segment', '').strip().lower()  # приводим к нижнему регистру

    if not start_str or not end_str:
        return Response({"error": "Не указаны даты"}, status=400)

    try:
        start_dt = make_aware(datetime.strptime(start_str, '%Y-%m-%d'))
        end_dt = make_aware(datetime.strptime(end_str, '%Y-%m-%d'))
    except Exception:
        return Response({"error": "Неверный формат даты"}, status=400)

    rows = []
    header = ['Группа', 'История', 'Просмотры', 'Время суток', 'Дата и время сбора']
    rows.append(header)

    for group_token in VKGroupToken.objects.all():
        token = group_token.access_token
        vk_group_id = group_token.group_id

        ads_qs = PublishedAd.objects.filter(
            group__vk_group_id=vk_group_id,
            published_at__gte=start_dt,
            published_at__lte=end_dt,
        ).exclude(story_id__isnull=True).exclude(story_owner_id__isnull=True)

        # Превращаем queryset в список и фильтруем по времени суток, если задан фильтр
        if time_segment_filter:
            ads = [ad for ad in ads_qs if get_time_segment(ad.published_at).lower() == time_segment_filter]
        else:
            ads = list(ads_qs)

        for ad in ads:
            story_id = ad.story_id
            owner_id = ad.story_owner_id
            time_segment = get_time_segment(ad.published_at)

            try:
                url = "https://api.vk.ru/method/stories.getStats"
                params = {
                    "access_token": token,
                    "owner_id": owner_id,
                    "story_id": story_id,
                    "v": "5.199"
                }
                response = requests.get(url, params=params, timeout=10)
                data = response.json()
                if "error" in data:
                    views_count = 0
                else:
                    stats = data.get("response", {})
                    views_obj = stats.get("views")
                    if views_obj and views_obj.get("state", "") == "on":
                        views_count = views_obj.get("count", 0)
                    else:
                        views_count = 0
            except Exception:
                views_count = 0

            fetched_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            group_link = f'https://vk.ru/club{vk_group_id}'
            rows.append([group_link, story_id, views_count, time_segment, fetched_at])

    return Response({"rows": rows})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def get_linked_accounts(request):
    accounts = LinkedVKAccount.objects.filter(user=request.user)

    data = []
    for acc in accounts:
        try:
            vk_id_int = int(acc.vk_user_id)
        except (TypeError, ValueError):
            vk_id_int = None
        groups_count = Group.objects.filter(added_via_vk_user_id=vk_id_int).count() if vk_id_int else 0
        data.append({
            'id': acc.id,
            'vk_user_id': acc.vk_user_id,
            'first_name': acc.first_name,
            'last_name': acc.last_name,
            'avatar': acc.avatar,
            'groups_count': groups_count
        })

    return JsonResponse({'accounts': data})


def update_story_views_for_range(start_datetime, end_datetime):
    """
    Получение просмотров для историй по дате
    """
    start_datetime = make_aware(start_datetime)
    end_datetime = make_aware(end_datetime)

    logger.info(f"🚀 Обновление просмотров для периода {start_datetime} - {end_datetime}")

    for group_token in VKGroupToken.objects.all():
        token = group_token.access_token
        vk_group_id = group_token.group_id

        ads = PublishedAd.objects.filter(
            group__vk_group_id=vk_group_id,
            published_at__range=(start_datetime, end_datetime),
        ).exclude(story_id__isnull=True, story_owner_id__isnull=True)

        logger.info(f"📦 Группа {vk_group_id} — найдено {ads.count()} историй")

        for ad in ads:
            story_id = ad.story_id
            owner_id = ad.story_owner_id
            time_segment = get_time_segment(ad.published_at)
            stat_date = ad.published_at.date()

            try:
                response = requests.get("https://api.vk.ru/method/stories.getStats", params={
                    "access_token": token,
                    "owner_id": owner_id,
                    "story_id": story_id,
                    "v": "5.199"
                })
                data = response.json()

                if "error" in data:
                    logger.warning(f"❌ Ошибка VK API для story {story_id}: {data['error']}")
                    continue

                stats = data.get("response", {})
                views_obj = stats.get("views")

                if views_obj and views_obj.get("state") == "on":
                    views_count = views_obj.get("count", 0)
                    StoryViewStats.objects.update_or_create(
                        ad=ad,
                        date=stat_date,
                        defaults={
                            "time_segment": time_segment,
                            "views": views_count
                        }
                    )
                    logger.info(f"✅ Сохранили {views_count} просмотров для story {story_id}")
                else:
                    logger.warning(f"⚠️ Нет просмотров (или state != 'on') для story {story_id}")
            except Exception as e:
                logger.exception(f"🔥 Ошибка при запросе VK для story {story_id}: {e}")


def get_views_stats(group_id, date_from, date_to, interval="day"):
    date_from = make_aware(datetime.combine(date_from, datetime.min.time()))
    date_to = make_aware(datetime.combine(date_to, datetime.max.time()))

    group_token = VKGroupToken.objects.filter(group_id=group_id).first()
    if not group_token:
        raise ValueError(f"Не найден токен для группы {group_id}")
    token = group_token.access_token

    ads = PublishedAd.objects.filter(
        group__vk_group_id=group_id,
        published_at__range=(date_from, date_to),
    ).exclude(story_id__isnull=True, story_owner_id__isnull=True)

    stats_by_period = defaultdict(int)

    for ad in ads:
        try:
            response = requests.get("https://api.vk.ru/method/stories.getStats", params={
                "access_token": token,
                "owner_id": ad.story_owner_id,
                "story_id": ad.story_id,
                "v": "5.199"
            })
            data = response.json()
            stats = data.get("response", {})
            views_obj = stats.get("views")

            views = views_obj.get("count", 0) if views_obj and views_obj.get("state") == "on" else 0

            if interval == "day":
                period_key = ad.published_at.strftime("%Y-%m-%d")
            elif interval == "month":
                period_key = ad.published_at.strftime("%Y-%m")
            elif interval == "year":
                period_key = ad.published_at.strftime("%Y")
            else:
                raise ValueError("Invalid interval")

            stats_by_period[period_key] += views
        except Exception as e:
            logger.warning(f"Ошибка при получении статистики для {ad}: {e}")

    return dict(stats_by_period)


def recalculate_story_rankings():
    """
    Пересчёт рейтингов
    """
    logger.info("🏁 Начинаем пересчёт рейтингов по дням/месяцам/годам")
    stats_by_date = defaultdict(list)

    # Группируем по датам
    for stat in StoryViewStats.objects.all().select_related("ad"):
        stats_by_date[stat.date].append(stat)

    for date, stats in stats_by_date.items():
        logger.info(f"📆 Обрабатываем {date} ({len(stats)} историй)")

        stats.sort(key=lambda s: s.views, reverse=True)
        for idx, stat in enumerate(stats, 1):
            stat.rank_day = idx

        # Месячный рейтинг
        year, month = date.year, date.month
        stats_month = StoryViewStats.objects.filter(date__year=year, date__month=month)
        month_ranking = sorted(stats_month, key=lambda s: s.views, reverse=True)
        month_rank_map = {s.id: idx + 1 for idx, s in enumerate(month_ranking)}

        # Годовой рейтинг
        stats_year = StoryViewStats.objects.filter(date__year=year)
        year_ranking = sorted(stats_year, key=lambda s: s.views, reverse=True)
        year_rank_map = {s.id: idx + 1 for idx, s in enumerate(year_ranking)}

        for stat in stats:
            stat.rank_month = month_rank_map.get(stat.id)
            stat.rank_year = year_rank_map.get(stat.id)
            stat.save(update_fields=["rank_day", "rank_month", "rank_year"])


def generate_year_ranges(start_date: date, end_date: date):
    """Вернуть список кортежей (start, end) по годам, покрывающим диапазон с учётом границы end_date."""
    years = []
    year_start = date(start_date.year, 1, 1)
    while year_start <= end_date:
        year_end = date(year_start.year, 12, 31)
        if year_end > end_date:
            year_end = end_date
        years.append((year_start, year_end))
        year_start = date(year_start.year + 1, 1, 1)
    return years


def generate_month_ranges(start_date: date, end_date: date):
    """Вернуть список кортежей (start, end) по месяцам, покрывающим диапазон с учётом границы end_date."""
    months = []
    month_start = start_date.replace(day=1)
    while month_start <= end_date:
        next_month = month_start + relativedelta(months=1)
        month_end = next_month - relativedelta(days=1)
        if month_end > end_date:
            month_end = end_date
        months.append((month_start, month_end))
        month_start = next_month
    return months


def recalculate_group_view_stats(start_date: date, end_date: date):
    """
    Агрегация просмотров и подсчёт рейтингов по группам за день, месяц и год.
    Для month и year агрегируем по всем месяцам/годам, которые пересекаются с диапазоном,
    учитывая, что последний период может быть усечён по end_date.
    """
    logger.info(f"🚀 Подсчитываем рейтинги групп с {start_date} по {end_date}")

    for period_type in ["day", "month", "year"]:
        if period_type == "day":
            trunc_func = TruncDate("date")
            query_ranges = [(start_date, end_date)]

        elif period_type == "month":
            trunc_func = TruncMonth("date")
            query_ranges = generate_month_ranges(start_date, end_date)

        elif period_type == "year":
            trunc_func = TruncYear("date")
            query_ranges = generate_year_ranges(start_date, end_date)

        else:
            continue

        by_period = defaultdict(list)

        for range_start, range_end in query_ranges:
            logger.debug(f"Обрабатываем {period_type} с {range_start} по {range_end}")

            aggregated = (
                StoryViewStats.objects
                .filter(date__gte=range_start, date__lte=range_end)
                .values("ad__group")
                .annotate(period=trunc_func)
                .annotate(total_views=Sum("views"))
            )

            for row in aggregated:
                by_period[row["period"]].append((row["ad__group"], row["total_views"]))

        logger.info(f"📅 {period_type.upper()}: агрегировано {len(by_period)} периодов")
        logger.debug(f"📊 Содержимое by_period: {dict(by_period)}")

        for period_value, group_views_list in by_period.items():
            group_views_list.sort(key=lambda x: x[1], reverse=True)

            for rank, (group_id, views) in enumerate(group_views_list, start=1):
                GroupViewStats.objects.update_or_create(
                    group_id=group_id,
                    date=period_value,
                    period_type=period_type,
                    defaults={
                        "views": views,
                        "rank": rank,
                    },
                )


def get_group_rating_stats(group_id: int, date_from: date, date_to: date, interval: str):
    qs = GroupViewStats.objects.filter(group__vk_group_id=group_id, period_type=interval)

    if interval == "year":
        # Фильтрация по году, чтобы попадали все даты с period = 1 января года
        # Можно выбрать все даты, где год >= date_from.year и <= date_to.year
        qs = qs.filter(date__year__gte=date_from.year, date__year__lte=date_to.year)
    else:
        qs = qs.filter(date__range=(date_from, date_to))

    stats = qs.order_by("date")

    result = {}
    for stat in stats:
        key = stat.date.strftime({
            "day": "%Y-%m-%d",
            "month": "%Y-%m",
            "year": "%Y"
        }[interval])
        result[key] = {
            "views": stat.views,
            "rank": stat.rank
        }
    print(result)

    return {"results": result}

class GroupRatingsAPIView(APIView):
    def get(self, request):
        logger.info(f"ЗАШЛИ")
        group_id = request.query_params.get("group_id")
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        interval = request.query_params.get("interval", "day")
        logger.info(f"ПОЛУЧЕННАЯ ДАТА: {group_id}, {date_from}, {date_to}, {interval}")
        if not all([group_id, date_from, date_to]):
            return Response({"error": "Missing required params"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            date_from = datetime.fromtimestamp(int(date_from)).date()
            date_to = datetime.fromtimestamp(int(date_to)).date()
        except (ValueError, OSError):
            return Response({"error": "Invalid date format"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            data = get_group_rating_stats(group_id, date_from, date_to, interval)
        except Exception as e:
            logger.exception("Ошибка в get_group_rating_stats")
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(data)
