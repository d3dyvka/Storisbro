from .models import Group, Video
import random
import logging

logger = logging.getLogger(__name__)

def distribute_videos_to_groups():
    """
    Распределяет видео по группам и публикует их.
    """
    try:
        groups = Group.objects.filter(auto_posting_enabled=True)
        videos = Video.objects.filter(is_published=False)
        
        if not groups.exists() or not videos.exists():
            logger.info("Нет доступных видео или активных групп для публикации.")
            return

        for group in groups:
            category = group.video_categories or []
            available_videos = videos.filter(category__in=category) if category else videos

            if available_videos.exists():
                video = random.choice(list(available_videos))
                
                # Публикуем видео (здесь предполагается, что публикация реализована)
                publish_video_to_vk(group, video)

                # Отмечаем видео как опубликованное
                video.is_published = True
                video.save()

                # Записываем публикацию
                VideoPublication.objects.create(video=video, group=group)

                logger.info(f"Видео {video.id} опубликовано в группе {group.name}.")
            else:
                logger.info(f"Нет доступных видео для группы {group.name}.")

    except Exception as e:
        logger.error(f"Ошибка при распределении видео: {e}")

def publish_video_to_vk(group, video):
    """
    Публикует видео в сообщество ВКонтакте.
    """
    try:
        # Используем токен группы для публикации
        access_token = group.access_token
        url = "https://api.vk.com/method/video.save"
        params = {
            'access_token': access_token,
            'v': '5.199',
            'name': video.title,
            'link': video.file_url,
        }
        
        response = requests.get(url, params=params)
        response.raise_for_status()
        logger.info(f"Видео успешно опубликовано в группе {group.name}.")
    
    except Exception as e:
        logger.error(f"Ошибка при публикации видео в группу {group.name}: {e}")
