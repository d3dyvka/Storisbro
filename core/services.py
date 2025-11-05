# core/services.py
import logging
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django.db.models import Sum, F
from django.db import transaction

from authentication.models import User
from communities.models import StoryViewStats, UserGroup

logger = logging.getLogger(__name__)


def mask_info(obj):
    return obj


def should_update_user(user, now=None):
    now = now or timezone.now()
    start_date = user.last_balance_update_at or user.registration_date
    if not start_date:
        return False
    return (now - start_date) >= timedelta(days=30)


def process_user_balance(user):
    now = timezone.now()
    start_date = user.last_balance_update_at or user.registration_date

    if not start_date:
        logger.warning(f"[BALANCE] У пользователя {user.id} ({getattr(user,'email',None)}) отсутствует start_date — пропускаем.")
        return False, "no_start_date"

    end_date = (start_date + timedelta(days=30))
    user_group_ids = list(UserGroup.objects.filter(user=user).values_list('group_id', flat=True))

    if not user_group_ids:
        user.last_balance_update_at = end_date
        user.save(update_fields=['last_balance_update_at'])
        logger.info(f"[BALANCE] Пользователь {user.id} не состоит в группах — обновлен last_balance_update_at => {end_date}")
        return False, "no_groups"

    total_views = StoryViewStats.objects.filter(
        ad__group_id__in=user_group_ids,
        date__gte=start_date.date(),
        date__lt=end_date.date()
    ).aggregate(total=Sum('views'))['total'] or 0

    if total_views <= 0:
        user.last_balance_update_at = end_date
        user.save(update_fields=['last_balance_update_at'])
        logger.info(f"[BALANCE] Для пользователя {user.id} нет просмотров за период {start_date.date()}..{end_date.date()}.")
        return False, "no_views"

    views_in_thousands = Decimal(total_views) / Decimal('1000')
    income = (views_in_thousands * Decimal('25')).quantize(Decimal('0.01'))

    User.objects.filter(pk=user.pk).update(replenishment_amount=F('replenishment_amount') + income,
                                          last_balance_update_at=end_date)

    logger.info(
        f"[BALANCE] Пользователю {user.id} начислено {income} руб. за {total_views} просмотров (period {start_date.date()}..{end_date.date()})."
    )

    return True, f"added_{income}"


def update_balances(dry_run=False, chunk_size=1000):
    now = timezone.now()
    # выбираем пользователей, у которых есть user_groups или у которых last_balance_update_at +30 <= now
    candidates = User.objects.filter(user_groups__isnull=False).distinct()

    total = candidates.count()
    logger.info(f"[BALANCE] Запуск массового обновления балансов — кандидатов: {total}")

    updated = 0
    skipped = 0
    errors = 0

    # обрабатываем по чанкам
    offset = 0
    qs = candidates.order_by('id')

    for user in qs:
        try:
            # проверяем пора ли обновлять
            if not should_update_user(user, now):
                skipped += 1
                continue

            if dry_run:
                logger.info(f"[BALANCE][DRYRUN] Будет обновлён пользователь {user.id}")
                updated += 0
                continue

            # process in atomic block for safety
            with transaction.atomic():
                ok, info = process_user_balance(user)
                if ok:
                    updated += 1
                else:
                    skipped += 1
        except Exception as e:
            errors += 1
            logger.exception(f"[BALANCE] Ошибка при обработке пользователя {user.id}: {e}")

    logger.info(f"[BALANCE] Завершено. Total candidates={total}, updated={updated}, skipped={skipped}, errors={errors}")
    return {"total": total, "updated": updated, "skipped": skipped, "errors": errors}
