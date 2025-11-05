import requests
from datetime import datetime
from .models import Video, TelegramChannel

def fetch_videos_from_telegram(channel_id, api_token):
    """
    Парсит видео из Telegram-канала по его ID.
    
    Args:
        channel_id (str): ID Telegram-канала.
        api_token (str): Токен Telegram-бота.
    
    Returns:
        list: Список видео, добавленных в базу.
    """
    try:
        url = f"https://api.telegram.org/bot{api_token}/getUpdates"
        response = requests.get(url)
        response.raise_for_status()
        
        updates = response.json().get('result', [])
        new_videos = []

        for update in updates:
            message = update.get('message', {})
            video = message.get('video')

            if video:
                telegram_video_id = video.get('file_id')
                file_url = f"https://api.telegram.org/file/bot{api_token}/{video.get('file_id')}"
                
                # Проверяем, есть ли уже такое видео в базе
                if not Video.objects.filter(telegram_video_id=telegram_video_id).exists():
                    video_instance = Video.objects.create(
                        telegram_video_id=telegram_video_id,
                        file_url=file_url,
                        title=message.get('caption', 'No Title'),
                        created_at=datetime.fromtimestamp(message.get('date', datetime.now().timestamp()))
                    )
                    new_videos.append(video_instance)
        
        return new_videos

    except Exception as e:
        raise Exception(f"Ошибка парсинга Telegram: {e}")
