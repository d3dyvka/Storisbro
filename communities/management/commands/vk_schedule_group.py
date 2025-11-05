# Файл: /ваше_приложение/management/commands/vk_schedule_group.py

from django.core.management.base import BaseCommand, CommandError
from django.db.models import ObjectDoesNotExist
import logging
from celery.exceptions import MaxRetriesExceededError 

# --- ИЗМЕНЕНИЕ: Импортируем все необходимые задачи и функции ---
from communities.models import CommunityStatus, Group 
from communities.tasks import (
    get_available_vk_applications, # Хелпер
    get_dynamics_ad_config,      # Хелпер
    publish_ad_for_group,     # Задача 1: Публикация рекламы
    publish_content_wave      # Задача 2: Публикация контента
)

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'СИНХРОННО запускает ПОЛНУЮ ЦЕПОЧКУ (Реклама + Контент) для указанной группы VK.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--group_id',
            type=int,
            required=True,
            help='ID группы VK (например, 231693223), для которой нужно запустить публикацию.'
        )

    def handle(self, *args, **options):
        # 1. Сбор данных (без изменений)
        target_group_id = options['group_id']
        self.stdout.write(f'Ищем статус публикации для группы ID: {target_group_id}...')

        try:
            group_obj = Group.objects.get(vk_group_id=target_group_id) 
            status_obj = CommunityStatus.objects.get(group=group_obj, is_enabled=True)
            status_id = status_obj.id
        except ObjectDoesNotExist:
            raise CommandError(
                self.style.ERROR(
                    f'❌ Ошибка: Не найден активный статус (CommunityStatus) для группы VK ID {target_group_id}. '
                    f'Проверьте, что группа добавлена и включена.'
                )
            )
        
        applications = get_available_vk_applications()

        if not applications:
            raise CommandError(self.style.ERROR('🚨 Нет доступных VK приложений (VKApplication) для публикации. Операция отменена.'))

        app_index = 0
        vk_app = applications[app_index]

        self.stdout.write(f'✅ Статус ID: {status_id} найден. Приложение: {vk_app.name}.')
        self.stdout.write(f'--- ЭТАП 1: ПУБЛИКАЦИЯ РЕКЛАМЫ ---')

        try:
            # 2. Получаем конфигурацию рекламы (логика из publish_ads_for_app)
            #
            ad_cfg = get_dynamics_ad_config(vk_app.get_access_token())

            if not ad_cfg:
                self.stdout.write(self.style.WARNING(f'⚠️ Нет конфигурации рекламы для приложения {vk_app.name}, пропускаем рекламу.'))
            else:
                self.stdout.write(f'Используем рекламное видео: {ad_cfg.get("filename")}')
                
                # 3. СИНХРОННЫЙ ЗАПУСК ЗАДАЧИ РЕКЛАМЫ
                result_ad = publish_ad_for_group.apply(
                    args=[app_index, status_id, ad_cfg], 
                    throw=True
                ).get()

                self.stdout.write(
                    self.style.SUCCESS(
                        f'🚀 ЭТАП 1 (Реклама) ЗАВЕРШЕН СИНХРОННО! Результат: {result_ad}'
                    )
                )

            # 4. СИНХРОННЫЙ ЗАПУСК ЗАДАЧИ КОНТЕНТА (Волна 0)
            # (Эта логика также находится в publish_ads_for_app)
            self.stdout.write(f'--- ЭТАП 2: ПУБЛИКАЦИЯ КОНТЕНТА (Волна 0) ---')
            
            result_content = publish_content_wave.apply(
                args=[app_index, [status_id], 0], # Волна 0
                throw=True
            ).get()

            self.stdout.write(
                self.style.SUCCESS(
                    f'🚀 ЭТАП 2 (Контент) ЗАВЕРШЕН СИНХРОННО! Результат: {result_content}'
                )
            )
            
            self.stdout.write(self.style.SUCCESS(f'\n🎉 ПОЛНАЯ ПУБЛИКАЦИЯ (Реклама + Контент Волна 0) ЗАВЕРШЕНА.'))
            
            # Примечание: 
            # Внутри 'publish_ad_for_group' и 'publish_ads_for_app'
            # также могут быть вызовы .apply_async() для запуска 2-й и 3-й волны контента. 
            # Они могут быть запущены АСИНХРОННО (поставлены в очередь), даже если эта команда завершилась.
            self.stdout.write(f'(Остальные 2 волны контента (1 и 2) могли быть поставлены в очередь Celery, если это настроено в ваших задачах.)')


        except MaxRetriesExceededError:
             self.stderr.write(self.style.ERROR(f'❌ Ошибка: Задача достигла максимального числа попыток и не выполнилась.'))
        except Exception as e:
            # Ловим любые другие ошибки, которые могут возникнуть в процессе публикации
            logger.exception("Ошибка при синхронном выполнении полной цепочки")
            self.stderr.write(self.style.ERROR(f'❌ СИНХРОННАЯ ОШИБКА: {e}'))
            raise CommandError(f'Синхронное выполнение завершилось ошибкой: {e}')

