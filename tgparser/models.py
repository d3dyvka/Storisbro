from django.db import models

class TelegramVideo(models.Model):
    file_id = models.CharField(max_length=200, unique=True)
    channel = models.CharField(max_length=50)
    file_path = models.URLField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.channel} - {self.file_id}"
