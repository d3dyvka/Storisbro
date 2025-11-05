# tasks.py
from celery import shared_task
from django.contrib.auth import get_user_model
from commission.services import recalculate_and_update_user_commission
from communities.views import get_valid_access_token
import logging
logger = logging.getLogger(__name__)
User = get_user_model()

@shared_task(bind=True)
def run_patch_task(self):
    users = User.objects.all() 
    
    logger.info(f"Начинается проверка комиссии для {users.count()} пользователей.")
    
    for user in users:
        try:
            try:
                token = get_valid_access_token(user)
                if token:
                    logger.info(f"[TOKEN REFRESH] Валидный access_token получен для user {user.id}")
                else:
                    logger.warning(f"[TOKEN REFRESH] Нет валидного access_token для user {user.id}")
            except Exception as e:
                logger.exception(f"[TOKEN REFRESH] Ошибка при обновлении токена для user {user.id}: {e}")
            try:
                recalculate_and_update_user_commission(user)
            except Exception as e:
                logger.exception(f"[COMMISSION] Ошибка при пересчёте комиссии для user {user.id}: {e}")
        except Exception as e:
            logger.exception(f"[COMMISSION] Ошибка {e}")

    logger.info("Проверка комиссии для всех пользователей завершена.")


@shared_task(bind=True)
def run_patch_task_button(self, user_id):
    try:
        user = User.objects.get(id=user_id)
        
        try:
            token = get_valid_access_token(user)
            if token:
                logger.info(f"[TOKEN REFRESH] Валидный access_token получен для user {user_id}")
            else:
                logger.warning(f"[TOKEN REFRESH] Не удалось получить валидный access_token для user {user_id}")
        except Exception as e:
            logger.exception(f"[TOKEN REFRESH] Ошибка при обновлении токена для user {user_id}: {e}")

        recalculate_and_update_user_commission(user)
        
        return f"Проверка комиссии для пользователя {user_id} успешно запущена и завершена."
    except User.DoesNotExist:
        logger.warning(f"[TASK] Пользователь с ID {user_id} не найден.")
        return f"Ошибка: Пользователь с ID {user_id} не найден."
    except Exception as e:
        logger.exception(f"[TASK] Ошибка при выполнении задачи для пользователя {user_id}: {e}")
        return f"Ошибка при выполнении задачи для пользователя {user_id}: {e}"
