import sys
import os
import logging
import io
import aiohttp
import asyncio
import django
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
load_dotenv(os.path.join(BASE_DIR, ".env"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", os.getenv("DJANGO_SETTINGS_MODULE", "config.settings"))
django.setup()



from aiogram import Bot, Dispatcher, F, types
from aiogram.enums import ContentType
from aiogram.fsm.storage.memory import MemoryStorage
import boto3
from asgiref.sync import sync_to_async  # <--- добавлено
from decouple import config

from tgparser.models import TelegramVideo



TELEGRAM_TOKEN = config("TELEGRAM_JCA_BOT_TOKEN")
S3_ACCESS_KEY = config("S3_ACCESS_KEY")
S3_SECRET_KEY = config("S3_SECRET_KEY")
S3_ENDPOINT = config("S3_ENDPOINT")
S3_BUCKET_NAME = "storisbro"
FOLDER_NAME = "ЖЦА"

DOWNLOAD_TIMEOUT = 120
MAX_RETRIES = 3
RETRY_BACKOFF = 1.0

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def mask_token(tok: str):
    if not tok:
        return "<none>"
    if len(tok) <= 10:
        return tok[:3] + "..." 
    return tok[:6] + "..." + tok[-4:]

logger.info(f"TELEGRAM_JCA_BOT_TOKEN: {mask_token(TELEGRAM_TOKEN)}")
logger.info(f"DJANGO_SETTINGS_MODULE: {os.environ.get('DJANGO_SETTINGS_MODULE')}")

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

session = boto3.session.Session()
s3 = session.client(
    service_name='s3',
    aws_access_key_id=S3_ACCESS_KEY,
    aws_secret_access_key=S3_SECRET_KEY,
    endpoint_url=S3_ENDPOINT,
)

async def db_video_exists(file_id: str) -> bool:
    return await sync_to_async(TelegramVideo.objects.filter(file_id=file_id).exists)()

async def db_get_or_create(file_id: str, channel: str, file_path: str):
    # get_or_create возвращает (obj, created)
    return await sync_to_async(TelegramVideo.objects.get_or_create)(
        file_id=file_id,
        defaults={"channel": channel, "file_path": file_path}
    )

async def upload_to_s3(bytes_data: bytes, bucket: str, key: str):
    """
    upload_fileobj блокирующая функция библиотеки boto3.
    Запускаем её в thread чтобы не блокировать event loop.
    """
    def _upload():
        s3.upload_fileobj(Fileobj=io.BytesIO(bytes_data), Bucket=bucket, Key=key)
    return await asyncio.to_thread(_upload)

async def download_with_retries(url: str, timeout_seconds: int, max_retries: int = 3, backoff: float = 1.0) -> bytes:
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    last_exc = None
    for attempt in range(1, max_retries + 1):
        try:
            async with aiohttp.ClientSession(timeout=timeout) as sess:
                async with sess.get(url) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status}")
                    return await resp.read()
        except Exception as e:
            last_exc = e
            logger.warning(f"[{FOLDER_NAME}] Ошибка скачивания (attempt={attempt}): {e}")
            if attempt < max_retries:
                await asyncio.sleep(backoff * attempt)
    raise last_exc

# ---------- Handlers ----------
@dp.startup()
async def on_startup():
    logger.info("[DEBUG] Бот успешно стартовал")

@dp.channel_post(
    F.content_type.in_(
        {ContentType.VIDEO, ContentType.ANIMATION, ContentType.DOCUMENT}
    )
)
async def handle_channel_video(message: types.Message):
    logger.info("[DEBUG] Вызван handler: handle_channel_video")
    # Определяем объект с file_id
    media = None
    if message.content_type == ContentType.VIDEO:
        media = message.video
    elif message.content_type == ContentType.ANIMATION:
        media = message.animation
    elif message.content_type == ContentType.DOCUMENT:
        # document может быть не видео — проверим mime/file_name
        doc = message.document
        if doc and ( (doc.mime_type and doc.mime_type.startswith("video/")) or (doc.file_name and doc.file_name.lower().endswith((".mp4", ".mov", ".mkv", ".webm")))):
            media = doc
        else:
            logger.info(f"[{FOLDER_NAME}] Получен document, но не video — пропускаем.")
            return

    if not media:
        logger.warning(f"[{FOLDER_NAME}] Сообщение без видео/animation/document-video — пропускаем")
        return

    file_id = media.file_id
    try:
        logger.info(f"[{FOLDER_NAME}] Получено видео: file_id={file_id}, size_attr={getattr(media, 'file_size', None)}, duration={getattr(media, 'duration', None)}")

        # Проверяем дубликат (по file_id)
        exists = await db_video_exists(file_id)
        if exists:
            logger.info(f"[{FOLDER_NAME}] file_id={file_id} уже в БД — пропускаем.")
            return

        file_info = await bot.get_file(file_id)
        logger.info(f"[{FOLDER_NAME}] Получен file_info: file_path={file_info.file_path}, file_size={file_info.file_size}")

        url = f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_info.file_path}"
        logger.info(f"[{FOLDER_NAME}] URL для скачивания: {url}")

        # Скачиваем (с ретраями)
        try:
            data = await download_with_retries(url, timeout_seconds=DOWNLOAD_TIMEOUT, max_retries=MAX_RETRIES, backoff=RETRY_BACKOFF)
            logger.info(f"[{FOLDER_NAME}] Размер загруженного видео: {len(data)} байт")
        except Exception as e:
            logger.error(f"[{FOLDER_NAME}] ❌ Ошибка при скачивании после {MAX_RETRIES} попыток: {e}")
            return

        # Формируем имя в S3
        filename = f"{FOLDER_NAME}/{file_id}.mp4"
        logger.info(f"[{FOLDER_NAME}] Загрузка в S3: bucket={S3_BUCKET_NAME}, key={filename}")

        # Загружаем в S3 в thread (не блокируем event loop)
        try:
            await upload_to_s3(data, S3_BUCKET_NAME, filename)
            logger.info(f"[{FOLDER_NAME}] Успешно загружено в S3")
        except Exception as s3_err:
            logger.error(f"[{FOLDER_NAME}] ❌ Ошибка при загрузке в S3: {s3_err}")
            return

        s3_url = f"{S3_ENDPOINT.rstrip('/')}/{S3_BUCKET_NAME}/{filename}"

        # Пишем в БД (get_or_create чтобы избежать дублей)
        try:
            obj, created = await db_get_or_create(file_id=file_id, channel=FOLDER_NAME, file_path=s3_url)
            if created:
                logger.info(f"[{FOLDER_NAME}] ✅ Видео {filename} записано в БД")
            else:
                logger.info(f"[{FOLDER_NAME}] Видео {filename} уже присутствует в БД")
        except Exception as db_err:
            logger.error(f"[{FOLDER_NAME}] ❌ Ошибка при записи в БД: {db_err}")

    except Exception as e:
        logger.exception(f"[{FOLDER_NAME}] ❌ Общая ошибка в обработке видео: {e}")

@dp.channel_post()
async def log_any_channel_post(message: types.Message):
    logger.info(f"[DEBUG] Любое сообщение в канал: type={message.content_type}")

# ---------- Main / Run ----------
async def main():
    logger.info("[DEBUG] Запуск main()")
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("[DEBUG] Webhook сброшен, стартуем polling")
    await dp.start_polling(bot)

def run():
    logger.info("[DEBUG] Запуск run()")
    asyncio.run(main())

if __name__ == "__main__":
    logger.info("[DEBUG] __main__ выполняется")
    run()
