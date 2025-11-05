from django.db import models
from django.conf import settings
from django.db.models import JSONField
import logging


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)



class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    avatar = models.URLField(null=True, blank=True)
    sex = models.IntegerField(choices=[(0, 'Не указан'), (1, 'Женский'), (2, 'Мужской')], null=True, blank=True)
    birthday = models.DateField(null=True, blank=True)

class VKToken(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    access_token = models.TextField()
    refresh_token = models.TextField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)  # Теперь поле может быть пустым


class Group(models.Model):
    vk_group_id = models.BigIntegerField(unique=True, verbose_name="ID группы ВКонтакте")
    name = models.CharField(max_length=255, verbose_name="Название группы")
    added_via_vk_user_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    photo = models.URLField(max_length=500, blank=True, verbose_name="Ссылка на изображение группы")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        logger.info(f"Сохранение группы {self.name} (ID: {self.vk_group_id})")
        super().save(*args, **kwargs)

class LinkedVKAccount(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='linked_vk_accounts')
    vk_user_id = models.CharField(max_length=255)
    access_token = models.TextField()
    refresh_token = models.TextField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'vk_user_id')

    def __str__(self):
        return f"{self.user.email} - VK {self.vk_user_id}"


class UserGroup(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_groups"
    )
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="users"
    )
    is_enabled = models.BooleanField(default=False)  # подключил ли пользователь автопостинг
    source = models.CharField(max_length=255, blank=True, null=True)  # откуда брать видео
    date_added = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "group")

    def __str__(self):
        return f"{self.user.email} — {self.group.name}"

    def save(self, *args, **kwargs):
        logger.info(f"Связывание пользователя {self.user.email} с группой {self.group.name}")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        logger.info(f"Удаление связи пользователя {self.user.email} с группой {self.group.name}")
        super().delete(*args, **kwargs)

class VKGroupToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='vk_group_tokens')
    group_id = models.BigIntegerField()
    access_token = models.TextField()
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('user', 'group_id')

    def __str__(self):
        return f"VKGroupToken user={self.user_id} group={self.group_id}"

class StatusCommunities(models.Model):
    status = models.CharField(max_length=300, verbose_name="Статус проверки")

    def __str__(self):
        return self.status
    
    class Meta:
        verbose_name = "Статус проверки сообщества"
        verbose_name_plural = "Статусы проверки сообществ"


class CommunityModel(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    name = models.CharField(max_length=350, verbose_name="Имя сообщества")
    # photo = models.URLField(verbose_name="Ссылка аватарки", null=True) # потом надо поменять на FileField
    count_members = models.PositiveIntegerField(verbose_name="Количество подписчиков", null=True)
    url = models.URLField(verbose_name="Ссылка сообщества")
    date = models.DateTimeField(auto_now_add=True, null=True)

    status_of_check = models.ForeignKey(
        StatusCommunities,
        on_delete=models.PROTECT,
        default=1,
        verbose_name="Статус"
    )

    status_commission = models.BooleanField(default=False, verbose_name="Статус ссылки")
    url_commission =  models.URLField(
        verbose_name="Ссылка которая должна быть в сообществе", 
        blank=True, 
        default="https://www.shopify.com/blog/low-investment-business-ideas" # поменять на реальную ссылку потом
    )
    group_id = models.BigIntegerField(verbose_name="ID группы ВКонтакте", null=True, blank=True)

    def __str__(self):
        return self.name
    
    class Meta:
        verbose_name = "Сообщество"
        verbose_name_plural = "Сообщества"


class Setting(models.Model):
    name = models.CharField(max_length=100, verbose_name="Название настройки")

    def __str__(self):
        return self.name
    
    class Meta:
        verbose_name = "Вид настройки"
        verbose_name_plural = "Виды настроек"


class CommunitySetting(models.Model):
    community = models.ForeignKey(CommunityModel, on_delete=models.CASCADE, verbose_name="Сообщество")
    status = models.ForeignKey(Setting, on_delete=models.CASCADE, verbose_name="Вид настройки")
    link_to_telegram = models.URLField(blank=True, null=True, verbose_name="Ссылка на телеграм канал")

    def __str__(self):
        return self.link_to_telegram
    
    class Meta:
        verbose_name = "Настройки сообщества"
        verbose_name_plural = "Настройки сообществ"


class VideoCategory(models.Model):
    name = models.CharField(max_length=100)
    telegram_channel = models.URLField()
    created_at = models.DateTimeField(auto_now_add=True)

class Video(models.Model):
    category = models.ForeignKey(VideoCategory, on_delete=models.CASCADE, related_name="videos")
    title = models.CharField(max_length=200)
    url = models.URLField()
    created_at = models.DateTimeField(auto_now_add=True)
    valid = models.BooleanField(default=True)  # Соответствует ли требованиям ВКонтакте

class Community(models.Model):
    vk_group_id = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    photo = models.URLField(blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="communities")

class CommunityVideoStatus(models.Model):
    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name="video_statuses")
    video = models.ForeignKey(Video, on_delete=models.CASCADE)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('community', 'video')

class TelegramChannel(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)  # Привязка к пользователю
    channel_id = models.CharField(max_length=255, unique=True)  # ID канала
    channel_name = models.CharField(max_length=255)  # Имя канала
    is_active = models.BooleanField(default=True)  # Статус активности

    def __str__(self):
        return self.channel_name

class CommunityStatus(models.Model):
    group = models.OneToOneField('Group', on_delete=models.CASCADE, related_name='status')
    is_enabled = models.BooleanField(default=False)
    current_source = models.CharField(
        max_length=10,
        choices=[
            ("МЦА", "МЦА"),
            ("ЖЦА", "ЖЦА"),
            ("СЦА", "СЦА"),
        ],
        default="МЦА"
    )
    
    ad_morning_enabled = models.BooleanField(default=True)
    ad_day_enabled = models.BooleanField(default=True)
    ad_evening_enabled = models.BooleanField(default=True)
   
    def __str__(self):
        return f"{self.group.name} | {'ON' if self.is_enabled else 'OFF'} | {self.current_source}"

class PublishedVideo(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    video = models.ForeignKey("tgparser.TelegramVideo", on_delete=models.CASCADE)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("group", "video")

class PublishedAd(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    ad_key = models.CharField(max_length=255)
    published_at = models.DateTimeField(auto_now_add=True)
    story_id = models.BigIntegerField(null=True, blank=True)
    story_owner_id = models.BigIntegerField(null=True, blank=True)
    link_url = models.URLField(null=True, blank=True)
class StoryViewStats(models.Model):
    ad = models.ForeignKey(PublishedAd, on_delete=models.CASCADE, related_name="view_stats")
    date = models.DateField()
    time_segment = models.CharField(max_length=10)  # "утро", "день", "вечер"
    views = models.PositiveIntegerField()
    rank_day = models.PositiveIntegerField(null=True, blank=True)
    rank_month = models.PositiveIntegerField(null=True, blank=True)
    rank_year = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("ad", "date")
        indexes = [
            models.Index(fields=["date"]),
        ]

class GroupViewStats(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="group_stats")
    date = models.DateField()
    period_type = models.CharField(max_length=10, choices=[("day", "Day"), ("month", "Month"), ("year", "Year")])
    views = models.PositiveIntegerField()
    rank = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("group", "date", "period_type")
        indexes = [
            models.Index(fields=["date", "period_type"]),
        ]
        
class Proxy(models.Model):
    """Модель для хранения и управления прокси-серверами."""
    host = models.CharField(max_length=100, verbose_name="Хост")
    port = models.IntegerField(verbose_name="Порт")
    username = models.CharField(max_length=100, blank=True, null=True, verbose_name="Имя пользователя")
    password = models.CharField(max_length=100, blank=True, null=True, verbose_name="Пароль")
    is_active = models.BooleanField(default=True, verbose_name="Активен")
    failure_count = models.IntegerField(default=0, verbose_name="Количество сбоев")
    last_used = models.DateTimeField(auto_now=True, verbose_name="Последнее использование")

    def __str__(self):
        return f"{self.host}:{self.port}"
    
    def get_proxy_url(self):
        """Возвращает URL прокси для requests."""
        if self.username and self.password:
            return f"http://{self.username}:{self.password}@{self.host}:{self.port}"
        return f"http://{self.host}:{self.port}"

    class Meta:
        verbose_name = "Прокси-сервер"
        verbose_name_plural = "Прокси-серверы"
        ordering = ['last_used'] # Сортируем, чтобы брать самый давно неиспользуемый


class PublicationTask(models.Model):
    """Модель для отслеживания статуса каждой отдельной публикации."""
    STATUS_CHOICES = [
        ('pending', 'В очереди'),
        ('in_progress', 'В работе'),
        ('success', 'Успешно'),
        ('failed', 'Ошибка'),
        ('retrying', 'Повторная попытка'),
    ]
    
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="publication_tasks")
    scheduled_for = models.DateTimeField(auto_now_add=True, verbose_name="Запланировано на")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="Завершено в")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name="Статус")
    error_message = models.TextField(blank=True, null=True, verbose_name="Сообщение об ошибке")
    celery_task_id = models.CharField(max_length=255, null=True, blank=True, db_index=True)

    def __str__(self):
        return f"Публикация в {self.group.name} от {self.scheduled_for.strftime('%Y-%m-%d %H:%M')}"

    class Meta:
        verbose_name = "Задача на публикацию"
        verbose_name_plural = "Задачи на публикацию"


class AdClickStat(models.Model):
    ad = models.ForeignKey("PublishedAd", on_delete=models.CASCADE, related_name="click_stats")
    date = models.DateField()
    clicks = models.IntegerField(default=0)

    class Meta:
        unique_together = ("ad", "date")

class VKApplication(models.Model):
    name = models.CharField(max_length=255, help_text="Название приложения для удобства")
    app_id = models.CharField(max_length=50, unique=True, help_text="ID VK приложения")
    client_secret = models.CharField(max_length=255, help_text="Секретный ключ приложения")
    service_access_key = models.TextField(help_text="Service Access Key для приложения")
    is_active = models.BooleanField(default=True, help_text="Активно ли приложение")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(null=True, blank=True, help_text="Когда последний раз использовалось")
    failure_count = models.IntegerField(default=0, help_text="Количество неудачных попыток")

    class Meta:
        db_table = 'vk_applications'

    def __str__(self):
        return f"VK App {self.name} (ID: {self.app_id})"

    def get_access_token(self):
        return self.service_access_key

class Errors(models.Model):
    LEVEL_CHOICES = (
        ('DEBUG','DEBUG'), ('INFO','INFO'), ('WARNING','WARNING'),
        ('ERROR','ERROR'), ('CRITICAL','CRITICAL'),
    )
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES, db_index=True)
    logger = models.CharField(max_length=256, db_index=True)
    message = models.TextField()
    pathname = models.CharField(max_length=512, null=True, blank=True)
    func_name = models.CharField(max_length=256, null=True, blank=True)
    lineno = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    extra = JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['level']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"[{self.created_at}] {self.level} {self.logger}: {self.message[:120]}"
