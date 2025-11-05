import logging

logger = logging.getLogger(__name__)

def publish_to_vk(group, video):
    logger.info(f"[VK] Публикация видео {video.id} в сообщество {group.name}")
