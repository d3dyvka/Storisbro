import django
import logging
import requests
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, CallbackContext
from download_video.models import Video
from django.core.files.base import ContentFile
from dotenv import load_dotenv

load_dotenv(dotenv_path="/root/Storisbro/.env")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_JCA_BOT_TOKEN")

# Настраиваем логирование
logging.basicConfig(level=logging.INFO)

# Функция обработки входящих видео
async def video_handler(update: Update, context: CallbackContext) -> None:
    message = update.message
    video = message.video

    if video is None:
        return

    chat_id = str(message.chat.id)
    category = "жца"  # Категория строго задана для бота ЖЦА

    file_id = video.file_id
    file = await context.bot.get_file(file_id)
    video_data = requests.get(file.file_path).content
    file_name = f"{file_id}.mp4"

    # Сохраняем в БД
    Video.objects.create(
        file=ContentFile(video_data, file_name),
        category=category
    )

    print(f"Chat ID: {message.chat.id}")
    await message.reply_text(f"Видео сохранено в категорию: {category}")

# Запуск бота
def main():
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.VIDEO, video_handler))
    
    print("Бот ЖЦА запущен...")
    app.run_polling()

if __name__ == "__main__":
    main()
