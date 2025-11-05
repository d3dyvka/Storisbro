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

from collections import defaultdict
from celery import shared_task
from tgparser.models import TelegramVideo
from .models import (
    PublishedVideo, CommunityStatus, Group, VKGroupToken,
    PublishedAd, Proxy, PublicationTask, VKApplication, AdClickStat, VKToken,
    LinkedVKAccount
)
from django.utils import timezone
from config.settings import SELECTEL_STORAGE_BASE_URL
import requests
import logging
import boto3
import io
import redis
import json
import time
import random
from django.utils import timezone
from django.db import transaction, IntegrityError
from django.db.models import F
from celery.exceptions import Retry
from rest_framework_simplejwt.tokens import UntypedToken
from datetime import datetime, time as dt_time, timedelta
from .rate_limiter import wait_token_slot, wait_proxy_slot, is_allowed, set_cooldown
from django.utils.timezone import now
from decouple import config
import vk_api
from botocore.config import Config as BotoConfig
from .models import PublicationSettings
from django.utils import timezone as dj_timezone
import math
import json as _json

logger = logging.getLogger(__name__)

VK_API_VERSION = "5.199"
redis_client = redis.Redis.from_url(config('CELERY_BROKER_URL'))
DEFAULT_AD_LINK = "https://t.me/+A1b_TqivbSxhOTFi"
BASE_DELAY = 1
MAX_RETRIES = 5
PROXY_FAILURE_THRESHOLD = 5000000000  # более реалистичный порог

# Задержки для разных типов публикаций
AD_POSTING_DELAY = 10  # секунд
CONTENT_POSTING_DELAY = 300  # 5 минут
PER_GROUP_SMALL_DELAY = 2
MAX_GROUPS_PER_ACCOUNT = 30  # лимит по аккаунту


# --------------------------- Утилиты ---------------------------
def slot_from_hour(hour: int) -> int:
    """Возвращает creative_slot: 1 = утро (<12), 2 = день (12-17), 3 = вечер (>=18)."""
    if hour < 12:
        return 1
    if hour < 18:
        return 2
    return 3

def get_publication_setting_for_slot(slot: int, now_date=None):
    """
    Возвращает одну настройку PublicationSettings для данного слота:
    - сначала ищем interval с текущей датой в интервале start_date..end_date,
    - если не найдено, берём use_mode='always' для слота,
    - возвращаем наиболее свежую запись (created_at DESC) если несколько.
    """
    now_date = now_date or dj_timezone.localdate()
    qs_interval = PublicationSettings.objects.filter(
        creative_slot=slot,
        use_mode='interval',
        start_date__lte=now_date,
        end_date__gte=now_date
    ).order_by('-created_at')
    if qs_interval.exists():
        return qs_interval.first()

    qs_always = PublicationSettings.objects.filter(
        creative_slot=slot,
        use_mode='always'
    ).order_by('-created_at')
    if qs_always.exists():
        return qs_always.first()
    return None

def parse_content_count(content_videos_field):
    """
    Разные варианты формата content_videos:
    - {"video": "123"} -> считаем len("123") = 3
    - integer -> возвращаем int
    - list -> возвращаем len(list)
    - string of digits -> len(string) (как в примере)
    """
    try:
        if content_videos_field is None:
            return 0
        if isinstance(content_videos_field, dict):
            v = content_videos_field.get('video')
            if isinstance(v, str) and v.isdigit():
                return len(v)
            if isinstance(v, int):
                return int(v)
            # если это список в dict
            if isinstance(v, list):
                return len(v)
        if isinstance(content_videos_field, list):
            return len(content_videos_field)
        if isinstance(content_videos_field, int):
            return int(content_videos_field)
        if isinstance(content_videos_field, str):
            # если строка с цифрами "123" => 3
            if content_videos_field.isdigit():
                return len(content_videos_field)
            # попытка распарсить JSON
            try:
                parsed = _json.loads(content_videos_field)
                return parse_content_count(parsed)
            except Exception:
                return 0
    except Exception:
        logger.exception("parse_content_count: невозможно распарсить content_videos")
    return 0

def parse_position_field(position_field):
    """
    position_field может быть: JSON-строкой, списком, csv-строкой '1,0,1'
    Возвращает list[int] (например [1,0,1]) или None.
    """
    if not position_field:
        return None
    if isinstance(position_field, list):
        return [int(x) for x in position_field]
    if isinstance(position_field, str):
        # попытка JSON
        try:
            parsed = _json.loads(position_field)
            if isinstance(parsed, list):
                return [int(x) for x in parsed]
        except Exception:
            pass
        # csv
        try:
            parts = [p.strip() for p in position_field.split(',') if p.strip() != '']
            return [int(x) for x in parts]
        except Exception:
            return None
    return None

def select_alternative_proxy(exclude_ids=None):
    try:
        exclude_ids = exclude_ids or []
        with transaction.atomic():
            qs = Proxy.objects.select_for_update(skip_locked=True).filter(is_active=True).exclude(id__in=exclude_ids).order_by('last_used')
            proxy = qs.first()
            if proxy:
                proxy.last_used = timezone.now()
                proxy.save(update_fields=['last_used'])
            return proxy
    except Exception:
        logger.exception("select_alternative_proxy: ошибка при выборе прокси")
        return None


def make_s3_client():
    session = boto3.session.Session()
    return session.client(
        service_name='s3',
        aws_access_key_id=config('S3_ACCESS_KEY'),
        aws_secret_access_key=config('S3_SECRET_KEY'),
        endpoint_url=config('S3_ENDPOINT'),
        region_name='ru-7',
        config=BotoConfig(signature_version='s3v4')
    )


def get_user_vk_ids(user):
    """
    Возвращает list[int] — vk_user_id: основной (user.vk_user_id) + linked accounts.
    LinkedVKAccount оставляем в модели, но таски не будут на него полагаться.
    """
    res = []
    main_vkid = getattr(user, 'vk_user_id', None)
    if main_vkid is not None:
        try:
            res.append(int(main_vkid))
        except Exception:
            pass
    for la in LinkedVKAccount.objects.filter(user=user):
        try:
            res.append(int(la.vk_user_id))
        except Exception:
            continue
    return res


def group_statuses_by_account(statuses):
    """
    Возвращает dict: vk_user_id (int or None) -> list(CommunityStatus)
    Группировка по Group.added_via_vk_user_id (bigint).
    """
    buckets = defaultdict(list)
    for status in statuses:
        try:
            g = status.group
            owner_vk = getattr(g, 'added_via_vk_user_id', None)
            if owner_vk is None:
                buckets[None].append(status)
            else:
                try:
                    owner_vk_int = int(owner_vk)
                except Exception:
                    owner_vk_int = owner_vk
                buckets[owner_vk_int].append(status)
        except Exception:
            logger.exception("group_statuses_by_account: ошибка при обработке статуса %s", getattr(status, 'id', None))
            continue
    return buckets


def make_vk_session(access_token: str, proxy_url: str = None, vk_app=None):
    """Создаёт vk_api session + requests.Session (with proxy if given)."""
    http_sess = requests.Session()
    http_sess.trust_env = False
    http_sess.headers.update({'User-Agent': 'vk-autoposter/1.0'})
    if proxy_url:
        http_sess.proxies = {'http': proxy_url, 'https': proxy_url}

    vk_kwargs = {'token': access_token, 'session': http_sess}
    try:
        if vk_app is not None:
            if getattr(vk_app, 'app_id', None):
                vk_kwargs['app_id'] = getattr(vk_app, 'app_id')
            if getattr(vk_app, 'client_secret', None):
                vk_kwargs['client_secret'] = getattr(vk_app, 'client_secret')
    except Exception:
        logger.exception('Ошибка при чтении полей VKApplication')

    vk_session = vk_api.VkApi(**vk_kwargs)
    vk = vk_session.get_api()
    upload = vk_api.VkUpload(vk_session)
    return vk_session, vk, http_sess, upload


def resolve_proxy_url(proxy):
    if not proxy:
        return None
    if isinstance(proxy, str):
        return proxy
    try:
        if hasattr(proxy, 'get_proxy_url') and callable(getattr(proxy, 'get_proxy_url')):
            return proxy.get_proxy_url()
    except Exception:
        logger.exception('resolve_proxy_url: ошибка при вызове get_proxy_url')
    try:
        if hasattr(proxy, 'url'):
            return proxy.url
    except Exception:
        logger.exception('resolve_proxy_url: ошибка при чтении proxy.url')
    logger.warning('resolve_proxy_url: неизвестный формат proxy')
    return None


# --------------------------- Proxy / Application selection ---------------------------

def get_available_vk_applications():
    try:
        return list(VKApplication.objects.filter(is_active=True).order_by('last_used'))
    except Exception as e:
        logger.error(f"Ошибка при получении VK приложений: {e}")
        return []


def get_application_proxy_pair(app_index, proxy_offset=0):
    """
    Возвращает (app, proxy) pair; блокирует выбранный прокси через select_for_update(skip_locked=True).
    """
    try:
        applications = list(VKApplication.objects.filter(is_active=True).order_by('last_used'))
        if not applications:
            logger.error("Нет доступных VK приложений")
            return None, None

        app = applications[app_index % len(applications)]

        with transaction.atomic():
            proxies_qs = Proxy.objects.select_for_update(skip_locked=True).filter(is_active=True).order_by('last_used')
            available_proxies = list(proxies_qs)
            if not available_proxies:
                logger.warning("Нет доступных прокси, публикация будет без прокси")
                app.last_used = timezone.now()
                app.save(update_fields=['last_used'])
                return app, None

            proxy_index = (app_index + proxy_offset) % len(available_proxies)
            proxy = available_proxies[proxy_index]
            proxy.last_used = timezone.now()
            proxy.save(update_fields=['last_used'])

        app.last_used = timezone.now()
        app.save(update_fields=['last_used'])

        logger.info(f"Выбрана пара: приложение {app.name} + прокси {getattr(proxy, 'id', None)}")
        return app, proxy

    except Exception as e:
        logger.exception(f"Ошибка при получении пары приложение-прокси: {e}")
        return None, None


def release_proxy(proxy_id):
    if proxy_id:
        Proxy.objects.filter(id=proxy_id).update(last_used=timezone.now())
        logger.info(f"Прокси {proxy_id} освобожден.")


def mark_proxy_as_failed(proxy_id):
    if not proxy_id:
        return
    try:
        proxy = Proxy.objects.get(id=proxy_id)
        proxy.failure_count = F('failure_count') + 1
        proxy.save(update_fields=['failure_count'])
        proxy.refresh_from_db()
        if proxy.failure_count >= PROXY_FAILURE_THRESHOLD:
            proxy.is_active = False
            proxy.save(update_fields=['is_active'])
            logger.warning(f"Прокси {proxy.id} отключен из-за множества сбоев.")
        else:
            logger.warning(f"Сбой прокси {proxy.id}. Счетчик ошибок: {proxy.failure_count}.")
    except Proxy.DoesNotExist:
        logger.error(f"Попытка пометить несуществующий прокси {proxy_id} как сбойный.")
    except Exception:
        logger.exception('Ошибка при пометке прокси как сбойного')


# --------------------------- S3 / AD CONFIG ---------------------------

def list_ad_keys(s3):
    try:
        response = s3.list_objects_v2(Bucket=config('S3_BUCKET_NAME'), Prefix="реклама/")
        contents = response.get('Contents', [])
        if not contents:
            logger.warning("[AUTOPOST] В папке 'реклама/' нет файлов.")
            return []
        sorted_keys = sorted(contents, key=lambda x: x['LastModified'], reverse=True)
        return [obj['Key'] for obj in sorted_keys]
    except Exception as e:
        logger.exception(f"[AUTOPOST] Ошибка получения рекламы из S3: {e}")
        return []


def get_dynamics_ad_config(service_access_key):
    s3 = make_s3_client()
    keys = list_ad_keys(s3)
    if not keys:
        logger.warning('[AUTOPOST] Нет файлов рекламы в S3 — реклама отключена')
        return None

    now_local = timezone.localtime()
    hour = now_local.hour
    tsi = 0 if hour < 12 else (1 if hour < 18 else 2)

    day_of_year = now_local.date().timetuple().tm_yday
    day_offset = (day_of_year + 1) % 2
    video_number = (day_offset * 3) + tsi + 1

    selected_key = f"реклама/{video_number}.mp4"
    short_link = vk_shorten_link(service_access_key, DEFAULT_AD_LINK) if service_access_key else DEFAULT_AD_LINK

    ad_cfg = {'filename': selected_key, 'link_text': 'to_store', 'link_url': short_link}
    logger.info(f"[AUTOPOST] Выбрано рекламное видео: {selected_key}")
    return ad_cfg


def download_video_from_s3(s3, key):
    try:
        s3_response = s3.get_object(Bucket=config('S3_BUCKET_NAME'), Key=key)
        return io.BytesIO(s3_response['Body'].read())
    except Exception as e:
        logger.exception(f"[AUTOPOST] Ошибка загрузки видео из S3 по ключу {key}: {e}")
        return None


# --------------------------- VK HELPERS ---------------------------

def vk_shorten_link(service_access_key: str, url: str) -> str:
    try:
        response = requests.get(
            "https://api.vk.ru/method/utils.getShortLink",
            params={'v': VK_API_VERSION, 'access_token': service_access_key, 'url': url},
            timeout=10
        ).json()
        if 'response' in response:
            return response['response'].get('short_url', url)
        logger.error(f"Ошибка при сокращении ссылки {url}: {response}")
        return url
    except Exception:
        logger.exception('vk_shorten_link exception')
        return url


def verify_group_token(vk, group_id):
    try:
        vk.groups.getById(group_id=group_id)
        return True
    except Exception:
        logger.exception(f"verify_group_token: токен некорректен для группы {group_id}")
        return False


def execute_vk_upload_with_app(group, vk_app, proxy_url, video_io, ad_text=None, ad_url=None):
    """
    Загружает видео в stories, используя access_token из VKGroupToken, а не из user.
    """
    group_token_obj = VKGroupToken.objects.filter(group_id=group.vk_group_id).first()
    if not group_token_obj:
        raise Exception(f"Нет VKGroupToken для группы {group.vk_group_id}")
    access_token = group_token_obj.access_token

    vk_session, vk, http_sess, upload = make_vk_session(access_token, proxy_url, vk_app)
    if not verify_group_token(vk, group.vk_group_id):
        raise Exception(f"Токен группы {group.vk_group_id} не прошёл валидацию")

    for attempt in range(1, 4):
        try:
            params_get_server = {'group_id': group.vk_group_id, 'add_to_news': 1, 'v': VK_API_VERSION}
            if ad_text and ad_url:
                params_get_server['link_text'] = ad_text
                params_get_server['link_url'] = ad_url

            wait_token_slot(access_token)
            if proxy_url:
                wait_proxy_slot(proxy_url)

            upload_response = vk.stories.getVideoUploadServer(**params_get_server)

            upload_url = upload_response.get('upload_url') or upload_response.get('response', {}).get('upload_url')
            if not upload_url:
                logger.error(f"Нет upload_url в ответе getVideoUploadServer: {upload_response}")
                raise requests.exceptions.RequestException(str(upload_response))

            files = {'video_file': ('story.mp4', video_io, 'video/mp4')}

            wait_token_slot(access_token)
            if proxy_url:
                wait_proxy_slot(proxy_url)

            upload_result = http_sess.post(upload_url, files=files, timeout=60)
            upload_result_json = upload_result.json()

            if 'error' in upload_result_json:
                code = upload_result_json['error'].get('error_code')
                if code == 9:
                    retry_after = upload_result_json['error'].get('retry_after', BASE_DELAY) + random.uniform(0, 1)
                    logger.warning(f"Flood control на upload, ждём {retry_after:.1f}s")
                    time.sleep(retry_after)
                    continue
                logger.error(f"Ошибка загрузки видео: {upload_result_json}")
                raise requests.exceptions.RequestException(str(upload_result_json))

            upload_results_str = upload_result_json.get('response', {}).get('upload_result') or upload_result_json.get('upload_result')
            if not upload_results_str:
                logger.error(f"Нет upload_result в ответе: {upload_result_json}")
                raise requests.exceptions.RequestException('No upload_result')

            time.sleep(random.uniform(2.5, 4.5))

            data_save = {'upload_results': upload_results_str, 'v': VK_API_VERSION}
            if ad_text and ad_url:
                data_save['link_text'] = ad_text
                data_save['link_url'] = ad_url

            save_response = vk.stories.save(**data_save)

            if isinstance(save_response, dict) and save_response.get('error'):
                code = save_response['error'].get('error_code')
                if code == 9:
                    retry_after = save_response['error'].get('retry_after', BASE_DELAY) + random.uniform(0, 1)
                    logger.warning(f"Flood control на stories.save, ждём {retry_after:.1f}s")
                    time.sleep(retry_after)
                    continue
                logger.error(f"Ошибка save от VK: {save_response}")
                raise requests.exceptions.RequestException(str(save_response))



            items = save_response.get('response', {}).get('items', []) if isinstance(save_response, dict) else []
            if items:
                story = items[0]
                return {'story_id': story.get('id'), 'story_owner_id': story.get('owner_id')}
            return None

        except requests.exceptions.RequestException as exc:
            logger.warning('RequestException in execute_vk_upload_with_app, attempt %s: %s', attempt, exc)
            if attempt < 3:
                time.sleep(BASE_DELAY + random.uniform(0, 1))
                continue
            raise
        except Exception:
            logger.exception('Неожиданная ошибка при execute_vk_upload_with_app')
            raise

    raise requests.exceptions.RequestException('Exceeded retries for execute_vk_upload_with_app')


# --------------------------- SCHEDULERS & TASKS ---------------------------

@shared_task(name='communities.tasks.schedule_publications_with_apps')
def schedule_publications_with_apps():
    """
    Планирование публикаций:
    - берём все включённые CommunityStatus,
    - группируем их по group.added_via_vk_user_id (vk id),
    - распределяем bucket'ы между доступными VKApplication (round-robin),
    - ставим publish_ads_for_app для каждого приложения.
    """
    try:
        statuses = list(CommunityStatus.objects.filter(is_enabled=True).select_related('group'))
        applications = get_available_vk_applications()

        if not applications:
            logger.error('Нет доступных VK приложений для публикации')
            return

        if not statuses:
            logger.info('Нет активных сообществ для публикации')
            return

        logger.info(f"Планирование публикаций: найдено {len(statuses)} сообществ и {len(applications)} приложений")

        buckets = group_statuses_by_account(statuses)
        # deterministic order of buckets
        sorted_keys = sorted(buckets.keys(), key=lambda x: (x is None, x))
        account_buckets = [buckets[k] for k in sorted_keys]

        # distribute buckets among apps
        apps_buckets = [[] for _ in range(len(applications))]
        for i, bucket in enumerate(account_buckets):
            apps_buckets[i % len(applications)].extend(bucket)

        for app_index, statuses_for_app in enumerate(apps_buckets):
            if not statuses_for_app:
                continue
            status_ids = [s.id for s in statuses_for_app]
            start_delay = app_index * 2
            publish_ads_for_app.apply_async(args=[app_index, status_ids], countdown=start_delay)

        logger.info('Все задачи на публикацию рекламы поставлены в очередь (по аккаунтам).')

    except Exception:
        logger.exception('Ошибка в schedule_publications_with_apps')
        raise


@shared_task(bind=True, max_retries=3)
def publish_ads_for_app(self, app_index, status_ids):
    """
    Планирует публикацию рекламы и затем контента для статусов, назначенных на конкретное приложение.
    """
    try:
        applications = get_available_vk_applications()
        if app_index >= len(applications):
            logger.error(f"Неверный индекс приложения: {app_index}")
            return
        vk_app = applications[app_index]

        ad_cfg = get_dynamics_ad_config(vk_app.get_access_token())
        if not ad_cfg:
            logger.warning(f'Нет конфигурации рекламы для приложения {vk_app.name}, пропускаем рекламу')
            publish_content_for_app.apply_async(args=[app_index, status_ids], countdown=5)
            return

        s3 = make_s3_client()

        for i, status_id in enumerate(status_ids):
            countdown = i * AD_POSTING_DELAY
            publish_ad_for_group.apply_async(args=[app_index, status_id, ad_cfg], countdown=countdown)

        total_ads_duration = len(status_ids) * AD_POSTING_DELAY
        publish_content_wave.apply_async(args=[app_index, status_ids, 0], countdown=total_ads_duration + 5)
        publish_content_wave.apply_async(args=[app_index, status_ids, 1], countdown=total_ads_duration + CONTENT_POSTING_DELAY + 5)
        publish_content_wave.apply_async(args=[app_index, status_ids, 2], countdown=total_ads_duration + CONTENT_POSTING_DELAY + 10)

    except Exception as exc:
        logger.exception('Критическая ошибка в publish_ads_for_app')
        try:
            raise self.retry(exc=exc, countdown=30)
        except Retry:
            raise


@shared_task(bind=True, max_retries=3)
def publish_ad_for_group(self, app_index, status_id, ad_cfg):
    tried_proxy_ids = set()
    try:
        applications = get_available_vk_applications()
        if app_index >= len(applications):
            logger.error(f"Неверный индекс приложения: {app_index}")
            return
        vk_app = applications[app_index]

        status = CommunityStatus.objects.select_related('group').get(id=status_id)
        group = status.group

        # определяем слот для текущего времени
        now_local = dj_timezone.localtime()
        current_slot = slot_from_hour(now_local.hour)

        # берём глобальную настройку публикаций для этого слота (если есть)
        setting = get_publication_setting_for_slot(current_slot, now_date=now_local.date())

        # если настройка есть и задано publication_time, проверяем время
        if setting and setting.publication_time:
            target_time = setting.publication_time
            # целевой datetime в локальной зоне на сегодня
            target_dt = dj_timezone.make_aware(datetime.combine(now_local.date(), target_time))
            seconds_to_target = (target_dt - now_local).total_seconds()
            # допускаем небольшую дельту -1..+60 сек (чтобы таск не реседулился бесконечно)
            if seconds_to_target > 60:
                logger.info(f"publish_ad_for_group: отложим публикацию для статуса {status_id} на {seconds_to_target:.1f}s,"
                            f" т.к. publication_time={target_time}")
                # реседулим таск на нужное время
                publish_ad_for_group.apply_async(args=[app_index, status_id, ad_cfg], countdown=math.ceil(seconds_to_target))
                return
            # если время уже прошло (минусовые секунды) — продолжаем публикацию

        # если есть настройка и она содержит add_file/add_url/position/content_videos/time_between_publications
        use_ad_file = None
        use_ad_url = None
        content_count = 0
        time_between_min = None
        position_list = None

        if setting:
            # подставим файл из настройки, если он есть
            if getattr(setting, 'add_file', None):
                # FileField.name хранит путь/ключ в S3, например "реклама/4.mp4"
                if setting.add_file.name:
                    use_ad_file = setting.add_file.name
            if getattr(setting, 'add_url', None):
                use_ad_url = setting.add_url
            content_count = parse_content_count(setting.content_videos)
            time_between_min = setting.time_between_publications or 0
            position_list = parse_position_field(setting.position)

        # Возможная логика: если position_list указана и первый элемент == 0 => публикуем контент сначала
        content_first = False
        if position_list and len(position_list) > 0 and int(position_list[0]) == 0:
            content_first = True

        # Подготовим финальный ad_cfg_for_upload (скопируем и заменим filename/link если есть)
        ad_cfg_final = ad_cfg.copy() if isinstance(ad_cfg, dict) else dict(ad_cfg or {})
        if use_ad_file:
            # ad_cfg_final['filename'] ожидает ключ S3. Убедимся что путь корректен.
            ad_cfg_final['filename'] = use_ad_file
        if use_ad_url:
            ad_cfg_final['link_url'] = use_ad_url

        # Если позиция требует сначала контент — запланируем сначала контент, потом текущую функцию (рекламу)
        if content_first and content_count > 0:
            # запланируем content_count волн контента, а затем эту функцию на выполнение
            delay_total = 0
            for n in range(content_count):
                # каждая публикация контента — это publish_content_wave на этот статус
                publish_content_wave.apply_async(args=[app_index, [status_id], 0], countdown=delay_total)
                delay_total += (time_between_min or 0) * 60
            # после публикаций контента запланируем рекламу
            publish_ad_for_group.apply_async(args=[app_index, status_id, ad_cfg], countdown=delay_total + 2)
            return

        # --- Существующая логика публикации рекламы (с учетом ad_cfg_final) ---
        s3 = make_s3_client()
        video_io = download_video_from_s3(s3, ad_cfg_final['filename'])
        if not video_io:
            logger.error(f"Не удалось загрузить рекламное видео {ad_cfg_final.get('filename')}")
            return

        attempts = 0
        success = False
        last_proxy = None
        while attempts < 2 and not success:
            proxy = None
            if attempts == 0:
                _, proxy = get_application_proxy_pair(app_index, proxy_offset=0)
            else:
                proxy = select_alternative_proxy(exclude_ids=list(tried_proxy_ids))

            proxy_url = resolve_proxy_url(proxy)
            if proxy:
                tried_proxy_ids.add(proxy.id)
                last_proxy = proxy

            try:
                upload_response = execute_vk_upload_with_app(
                    group=group,
                    vk_app=vk_app,
                    proxy_url=proxy_url,
                    video_io=video_io,
                    ad_text=ad_cfg_final.get('link_text'),
                    ad_url=ad_cfg_final.get('link_url') or ad_cfg_final.get('link_url')  # внешний URL
                )
                success = True
            except Exception as e:
                success = False
                is_proxy_error = isinstance(e, (requests.exceptions.ProxyError, requests.exceptions.ConnectionError,
                                                requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout))
                logger.warning(
                    f"publish_ad_for_group: попытка {attempts + 1} для группы {group.vk_group_id} завершилась ошибкой: {e} (proxy_error={is_proxy_error})")
                if proxy and is_proxy_error:
                    try:
                        mark_proxy_as_failed(proxy.id)
                    except Exception:
                        logger.exception('Ошибка при пометке прокси как failed')
                    attempts += 1
                    time.sleep(BASE_DELAY + random.uniform(0, 1))
                    continue
                else:
                    logger.exception(f"Ошибка при загрузке рекламы для группы {group.vk_group_id}: {e}")
                    return

        if success and upload_response:
            PublishedAd.objects.create(
                group=group,
                ad_key=ad_cfg_final.get('filename'),
                published_at=timezone.now(),
                story_id=upload_response.get('story_id'),
                story_owner_id=upload_response.get('story_owner_id'),
                link_url=ad_cfg_final.get('link_url')
            )
            logger.info(f"✅ Реклама опубликована в {group.name} через приложение {vk_app.name}")

            # если позиция требует после рекламы контент — ставим серию content_count публикаций
            if content_count > 0:
                # планируем content_count публикаций через time_between_min (в минутах)
                base_delay = 5
                for n in range(content_count):
                    countdown = base_delay + n * (time_between_min or 0) * 60
                    # publish_content_wave будет публиковать контент именно в эту группу (status_id)
                    publish_content_wave.apply_async(args=[app_index, [status_id], 0], countdown=countdown)

        if last_proxy:
            release_proxy(last_proxy.id)

    except Exception as e:
        logger.exception(f"Ошибка публикации рекламы в статус {status_id}: {e}")
        try:
            raise self.retry(exc=e, countdown=min(60, 2 ** self.request.retries))
        except Retry:
            raise


@shared_task(bind=True, max_retries=3)
def publish_content_wave(self, app_index, status_ids, wave_number):
    try:
        applications = get_available_vk_applications()
        if app_index >= len(applications):
            logger.error(f"Неверный индекс приложения для контента: {app_index}")
            return
        vk_app = applications[app_index]

        s3 = make_s3_client()
        statuses = [CommunityStatus.objects.select_related('group').get(id=sid) for sid in status_ids]

        for i, status in enumerate(statuses):
            proxy = None
            try:
                group = status.group

                if not status.current_source or status.current_source == 'NO':
                    logger.info(f"Контент отключен для группы {group.vk_group_id}, пропускаем")
                    continue

                proxy_offset = i + wave_number * len(statuses)
                _, proxy = get_application_proxy_pair(app_index, proxy_offset=proxy_offset)
                proxy_url = resolve_proxy_url(proxy)

                used_video_ids = PublishedVideo.objects.filter(group=group).values_list('video_id', flat=True)
                available_videos = TelegramVideo.objects.filter(channel=status.current_source).exclude(
                    id__in=used_video_ids)

                if not available_videos.exists():
                    PublishedVideo.objects.filter(group=group).delete()
                    available_videos = TelegramVideo.objects.filter(channel=status.current_source)

                if not available_videos.exists():
                    logger.warning(f"Нет видео в канале {status.current_source} для группы {group.vk_group_id}")
                    continue

                video = available_videos.order_by('?').first()

                try:
                    with transaction.atomic():
                        PublishedVideo.objects.create(group=group, video=video)
                except IntegrityError:
                    logger.info(f"Видео {video.id} уже зарезервировано для группы {group.vk_group_id}, пропускаем")
                    continue

                key = video.file_path.replace(
                    f"https://{config('S3_ENDPOINT').replace('https://', '')}/{config('S3_BUCKET_NAME')}/", ""
                )

                video_io = download_video_from_s3(s3, key)
                if not video_io:
                    logger.error(f"Не удалось загрузить видео {key} для группы {group.vk_group_id}")
                    PublishedVideo.objects.filter(group=group, video=video).delete()
                    continue

                try:
                    upload_response = execute_vk_upload_with_app(
                        group=group,
                        vk_app=vk_app,
                        proxy_url=proxy_url,
                        video_io=video_io
                    )
                except Exception as exc:
                    logger.exception(f"Ошибка при загрузке контента для группы {group.vk_group_id}: {exc}")
                    if proxy:
                        try:
                            mark_proxy_as_failed(proxy.id)
                        except Exception:
                            logger.exception('Ошибка при пометке прокси как failed')
                    PublishedVideo.objects.filter(group=group, video=video).delete()
                    continue

                if upload_response:
                    PublishedVideo.objects.filter(group=group, video=video).update(published_at=timezone.now())
                    set_cooldown(group.vk_group_id)
                    logger.info(f"✅ Контентное видео {video.id} опубликовано в {group.name} (волна {wave_number})")

                if proxy:
                    release_proxy(proxy.id)

                time.sleep(PER_GROUP_SMALL_DELAY)

            except Exception as e:
                logger.exception(f"Ошибка публикации контента в группу {getattr(status, 'group', None)}: {e}")
                if proxy:
                    try:
                        mark_proxy_as_failed(proxy.id)
                    except Exception:
                        logger.exception('Ошибка при пометке прокси как failed')
                continue

    except Exception as exc:
        logger.exception('Критическая ошибка в publish_content_wave')
        try:
            raise self.retry(exc=exc, countdown=60)
        except Retry:
            raise


# --------------------------- Доп. таски ---------------------------

@shared_task
def cleanup_old_published_videos():
    try:
        cutoff_date = now() - timedelta(days=30)
        deleted_count, _ = PublishedVideo.objects.filter(created_at__lt=cutoff_date).delete()
        logger.info(f"Очищено {deleted_count} старых записей PublishedVideo")
    except Exception:
        logger.exception('Ошибка при очистке старых записей')
        raise


@shared_task
def monitor_vk_applications():
    try:
        failed_apps = VKApplication.objects.filter(is_active=True, failure_count__gte=100)
        for app in failed_apps:
            app.is_active = False
            app.save(update_fields=['is_active'])
            logger.warning(f"VK приложение {app.name} деактивировано ({app.failure_count})")

        if now().weekday() == 0:
            VKApplication.objects.filter(failure_count__gt=0).update(failure_count=0)
            logger.info('Сброшены счетчики ошибок для всех VK приложений')
    except Exception:
        logger.exception('Ошибка при мониторинге VK приложений')
        raise


@shared_task
def daily_update_story_ratings():
    try:
        logger.info('Starting daily_update_story_ratings task')
        from .views import update_story_views_for_range, recalculate_story_rankings, recalculate_group_view_stats

        today = now().date()
        start_date = today - timedelta(days=6)
        start_datetime = datetime.combine(start_date, dt_time.min)
        end_datetime = datetime.combine(today, dt_time.max)

        update_story_views_for_range(start_datetime=start_datetime, end_datetime=end_datetime)
        recalculate_story_rankings()
        recalculate_group_view_stats(start_date, today)
        logger.info('daily_update_story_ratings completed')

        ads = PublishedAd.objects.filter(published_at__gte=now() - timedelta(hours=24))
        for ad in ads:
            if not ad.link_url or 'vk.cc/' not in ad.link_url:
                continue
            key = ad.link_url.split('/')[-1]
            token_obj = VKGroupToken.objects.filter(group_id=ad.group.vk_group_id).first()
            if not token_obj:
                continue
            access_token = token_obj.access_token
            try:
                response = requests.get(
                    'https://api.vk.ru/method/utils.getLinkStats',
                    params={'key': key, 'interval': 'day', 'intervals_count': 1, 'access_token': access_token,
                            'v': VK_API_VERSION},
                    timeout=10
                ).json()
                if 'response' in response and response['response'].get('stats'):
                    clicks = response['response']['stats'][0].get('views', 0)
                    AdClickStat.objects.update_or_create(ad=ad, date=today, defaults={'clicks': clicks})
                    logger.info(f"Обновлены клики для {ad.id}: {clicks}")
                else:
                    logger.warning(f"Пустая статистика для {ad.link_url}: {response}")
            except Exception:
                logger.exception(f"Ошибка получения статистики для {ad.link_url}")

    except Exception:
        logger.exception('Error in daily_update_story_ratings')
        raise
