from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()

class AppForPayments(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_PAID = 'paid'
    STATUS_DECLINED = 'declined'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_PAID, 'Paid'),
        (STATUS_DECLINED, 'Declined'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='withdrawal_requests')
    amount = models.DecimalField(max_digits=10, decimal_places=2)  # Сумма
    details = models.CharField(max_length=64, help_text="Маска реквизитов (например **** **** **** 1111)")
    details_hash = models.CharField(max_length=64, null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"AppForPayments(id={self.id}, user={self.user.id}, amount={self.amount}, status={self.status})"
