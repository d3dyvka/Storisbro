# core/tasks.py
import logging
from celery import shared_task

from core.services import update_balances

logger = logging.getLogger(__name__)


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={'max_retries': 3})
def update_balances_task(self):
    logger.info("[CELERY] Запуск задачи update_balances_task")
    try:
        result = update_balances(dry_run=False)
        logger.info(f"[CELERY] update_balances_task result: {result}")
        return result
    except Exception as exc:
        logger.exception("[CELERY] Ошибка в update_balances_task")
        raise exc
