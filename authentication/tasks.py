from celery import shared_task
from django.core.mail import send_mail

from authentication.models import User


@shared_task
def user_created(user_id, confirmation_code):
    user = User.objects.get(id=user_id)
    subject = 'Приветствую в нашем сервисе'
    message = f'Дорогой пользователь,\n\n' \
              f'Пожалуйста, подтвердите вашу почту, используя следующий код: {confirmation_code}.'
    mail_sent = send_mail(subject, message, 'storisbro@mail.ru', [user.email])
    logger.info(f"Email sent to {user.email}: {mail_sent}")
    return mail_sent


@shared_task
def user_login_code(user_id, confirmation_code):
    user = User.objects.get(id=user_id)
    subject = 'Приветствую в нашем сервисе'
    message = f'Дорогой пользователь,\n\n' \
              f'Пожалуйста, подтвердите вашу почту для входа, используя следующий код: {confirmation_code}.'
    mail_sent = send_mail(subject, message, 'storisbro@mail.ru', [user.email])
    return mail_sent


@shared_task
def password_change_code(email, confirmation_code):
    # user = User.objects.get(email=email)
    subject = 'Приветствую в нашем сервисе'
    message = f'Дорогой пользователь,\n\n' \
              f'Пожалуйста, введите для смены пароля следующий код: {confirmation_code}.'
    mail_sent = send_mail(subject, message, 'storisbro@mail.ru', [email])
    return mail_sent


@shared_task
def email_change_code(email, confirmation_code):
    # user = User.objects.get(email=email)
    subject = 'Приветствую в нашем сервисе'
    message = f'Дорогой пользователь,\n\n' \
              f'Пожалуйста, введите для смены почты следующий код: {confirmation_code}.'
    mail_sent = send_mail(subject, message, 'storisbro@mail.ru', [email])
    return mail_sent
# Создать класс notification
