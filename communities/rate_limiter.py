import time
import random
import redis
from decouple import config
from django.conf import settings
from datetime import timedelta

redis_client = redis.Redis.from_url(config("CELERY_BROKER_URL"))

TOKEN_LIMIT = 3   # не более 3 запросов в секунду на один access_token
PROXY_LIMIT = 2   # не более 2 запросов в секунду на один прокси

def is_allowed(group_id: int) -> bool:
    """
    Проверяет, можно ли публиковать для данной группы (нет активной блокировки).
    """
    key = f"group_lock:{group_id}"
    return not redis_client.exists(key)

def set_cooldown(group_id: int, cooldown_minutes: int = 4) -> None:
    """
    Устанавливает блокировку публикации для группы на cooldown_minutes.
    """
    key = f"group_lock:{group_id}"
    redis_client.set(key, "1", ex=timedelta(minutes=cooldown_minutes))


def _allow_request(key: str, limit: int) -> bool:
    """
    Универсальный лимитер.
    В Redis храним sorted set с timestamp'ами.
    """
    now = time.time()
    bucket = f"rate:{key}"

    with redis_client.pipeline() as pipe:
        pipe.zadd(bucket, {now: now})
        pipe.zremrangebyscore(bucket, 0, now - 1)   # оставляем только события за последнюю секунду
        pipe.zcard(bucket)
        pipe.expire(bucket, 1)
        count = pipe.execute()[-2]

    return count <= limit

def wait_for_slot(key: str, limit: int, base_delay: float = 0.5):
    """
    Ждём, пока лимит не освободится.
    """
    while not _allow_request(key, limit):
        time.sleep(base_delay + random.uniform(0, 0.2))  # немного джиттера

def wait_token_slot(token: str):
    wait_for_slot(f"token:{hash(token)}", TOKEN_LIMIT)

def wait_proxy_slot(proxy_id: int | None):
    if proxy_id:
        wait_for_slot(f"proxy:{proxy_id}", PROXY_LIMIT)
