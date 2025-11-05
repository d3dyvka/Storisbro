from django.db import models
from django.conf import settings


class DailyVisits(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Пользователь"
    )
    session_key = models.CharField(
        max_length=40,
        null=True,
        blank=True,
        verbose_name="Ключ сессии"
    )
    date = models.DateField(
        auto_now_add=True,
        verbose_name="Дата визита"
    )
    class Meta:
        unique_together = (('user', 'date'), ('session_key', 'date'))
        verbose_name = "Ежедневное посещение"
        verbose_name_plural = "Ежедневные посещения"

    def __str__(self):
        if self.user:
            return f"Визит пользователя {self.user.email} - {self.date}"
        return f"Визит анонима ({self.session_key}) - {self.date}"
