from django.contrib.auth.models import PermissionsMixin, Group, Permission
from django.db import models
from django.contrib.auth.base_user import BaseUserManager, AbstractBaseUser
import secrets
from django.db import models


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')

        email = self.normalize_email(email)
        right_email = email.lower()
        user = self.model(email=right_email, **extra_fields)
        user.set_password(password)
        # user.is_active = True
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    username = models.CharField(null=True, unique=True)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    groups = models.ManyToManyField(Group, related_name='users')
    user_permissions = models.ManyToManyField(Permission, related_name='users')
    logged_in_with_new_device = models.BooleanField(default=False)
    name = models.CharField(max_length=100, verbose_name='Имя пользователя', blank=True, null=True)
    status_commission = models.BooleanField(default=False, verbose_name="Статус пониженной комиссии")
    commission_rate = models.DecimalField(
        max_digits=6, decimal_places=2, default=100.00, verbose_name="Текущая комиссия (%)"
    )
    commission_granted_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Дата выдачи пониженной комиссии"
    )
    commission_locked_until = models.DateTimeField(
        null=True, blank=True, verbose_name="Период пониженной комиссии до"
    )
    commission_fixed_to_fallback = models.BooleanField(
        default=False, verbose_name="Зафиксировано fallback (20%)"
    )
    commission_fallback_rate = models.DecimalField(
        max_digits=6, decimal_places=2, default=20.00, verbose_name="Фоллбек ставка (%)"
    )
    is_showed_instructions = models.BooleanField(default=False, verbose_name="Просмотрена ли инструкция")
    status_owner = models.BooleanField(default=False, verbose_name='Статус владельца')
    statu_client = models.BooleanField(default=False, verbose_name='Статус заказчика')
    vk_id = models.CharField(max_length=500, verbose_name='VK id', blank=True, null=True)
    first_name = models.CharField(max_length=30, verbose_name='Имя', blank=True, null=True)
    last_name = models.CharField(max_length=30, verbose_name='Фамилия', blank=True, null=True)
    avatar = models.URLField(max_length=1000, blank=True, null=True, verbose_name="Аватар ВКонтакте")
    vk_user_id = models.CharField(max_length=500, verbose_name='VK ID', blank=True, null=True)
    sex = models.IntegerField(choices=[(0, 'Не указан'), (1, 'Женский'), (2, 'Мужской')], null=True, blank=True)
    device_id = models.CharField(max_length=255, blank=True, null=True, verbose_name="Device ID")
    birthday = models.DateField(blank=True, null=True, verbose_name="Дата рождения")
    count_of_visit = models.PositiveIntegerField(default=0, verbose_name='Количество посещений на сайте')
    registration_date = models.DateTimeField(auto_now_add=True, null=True)
    replenishment_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    withdrawal_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    service_income = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    community_count = models.PositiveIntegerField(default=0)
    creative_count = models.PositiveIntegerField(default=0)
    UID = models.CharField(max_length=100, unique=True, null=True, verbose_name="UID пользователя")
    
    last_balance_update_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Дата последнего обновления баланса"
    ) 

    objects = UserManager()

    USERNAME_FIELD = 'email'


class AllowedEmail(models.Model):
    email = models.EmailField(unique=True)

    def __str__(self):
        return self.email

