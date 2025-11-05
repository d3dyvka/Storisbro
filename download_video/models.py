from django.db import models
import os

def video_upload_path(instance, filename):
    """Генерирует путь для загрузки видео по категории."""
    return os.path.join("videos", instance.category, filename)

class Video(models.Model):
    CATEGORY_CHOICES = [
        ("мца", "МЦА"),
        ("жца", "ЖЦА"),
        ("сца", "СЦА"),
    ]

    file = models.FileField(upload_to=video_upload_path, default="")
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, default="сца")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Видео ({self.category}) от {self.uploaded_at}"
