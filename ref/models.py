# ref/models.py

from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Q # Импортируем Q

class Referral(models.Model):
    referrer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='given_referrals')
    referral = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='referral_info')
    date = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['referral'], name='unique_referral'),
            models.CheckConstraint(
                check=~Q(referrer=models.F('referral')),
                name='not_self_referral'
            )
        ]

    def clean(self):
        if self.referrer == self.referral:
            raise ValidationError("Нельзя быть рефералом самому себе.")

    def __str__(self):
        return f"{self.referrer.email} привлек {self.referral.email}"
