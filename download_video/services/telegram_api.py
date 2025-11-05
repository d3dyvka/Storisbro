import telegram
from .video_processor import validate_video

class TelegramService:
    def __init__(self, bot_token):
        self.bot = telegram.Bot(token=bot_token)

    def fetch_videos(self, channel_id):
        updates = self.bot.get_chat_history(chat_id=channel_id, limit=50)
        videos = []
        for message in updates:
            if message.video:
                videos.append({
                    'file_id': message.video.file_id,
                    'title': message.caption or "",
                    'is_valid': validate_video(message.video),
                })
        return videos

    def delete_invalid_video(self, channel_id, message_id):
        self.bot.delete_message(chat_id=channel_id, message_id=message_id)
