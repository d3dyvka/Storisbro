import secrets
import json
import random
import string
import redis
import logging
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import TemplateView
from rest_framework import status, permissions, exceptions
from rest_framework.generics import CreateAPIView, UpdateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import api_view
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from django_ratelimit.decorators import ratelimit
from .serializers import UserLoginSerializer, UserProfileSerializer, UserCreateSerializer, UserSerializer
from .tasks import user_created, password_change_code, email_change_code
from rest_framework.permissions import IsAuthenticated
from .serializers import invalidate_existing_tokens

logger = logging.getLogger(__name__)
User = get_user_model()


class Home(TemplateView):
    template_name = "Home.html"


class UserCreateAPIView(CreateAPIView):
    queryset = User.objects.all()
    serializer_class = UserCreateSerializer
    
class BannedUserAPIView(UpdateAPIView):
    """Блокировка пользователя"""
    queryset = User.objects.all()
    serializer_class = UserSerializer


class UserAPIView(APIView):
    """Получение всех пользователей"""
    def get(self, request):
        users = User.objects.all()
        serializer = UserSerializer(users, many=True)
        return Response(serializer.data)


class UserOneAPIView(APIView):
    """Получение пользователя по ID"""
    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        serializer = UserSerializer(user)
        return Response(serializer.data)


class SearchEmail(APIView):
    """Поиск пользователя по email"""
    def get(self, request, email):
        user = get_object_or_404(User, email=email)
        serializer = UserSerializer(user)
        return Response(serializer.data)


class ObtainTokenView(TokenObtainPairView):
    """Выдача JWT-токенов"""
    serializer_class = UserLoginSerializer


class RefreshTokenView(TokenRefreshView):
    """Обновление JWT-токена"""
    pass

class CustomTokenRefreshView(TokenRefreshView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        
        if response.status_code == 200:
            data = response.data
            access_token = data.get("access")
            refresh_token = data.get("refresh")

            # logger.debug(f"ACCESS_TOKEN: {access_token}")
            # logger.debug(f"REFRESH_TOKEN: {refresh_token}")

        return response

class TokenCheckView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        backend_access_token = request.auth  # Полученный через DRF JWT
        frontend_access_token = request.data.get("access_token")

        if not frontend_access_token:
            auth_header = request.headers.get("Authorization", "")
            parts = auth_header.split()

            if len(parts) == 2 and parts[0].lower() == "bearer":
                frontend_access_token = parts[1]
                frontend_access_token.rstrip()

        logger.debug(f"Backend ACCESS_TOKEN: {backend_access_token}")
        logger.debug(f"Frontend ACCESS_TOKEN: {frontend_access_token}")

        if str(backend_access_token) != str(frontend_access_token):
            logger.warning("❌ Access-токены не совпадают!")
        else:
            logger.info("✅ Access-токены совпадают!")

        return Response({"message": "Tokens checked"}, status=200)


class UserProfileAPIView(APIView):
    """Просмотр и редактирование профиля"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data)

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AllEmailUsersAPIView(APIView):
    """Проверка существования email"""
    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response({"error": "Не указана почта для проверки"}, status=status.HTTP_400_BAD_REQUEST)

        exists = User.objects.filter(email=email).exists()
        return Response({"exists": exists}, status=status.HTTP_200_OK)


def confirmation(user):
    if not user.id:
        user.save()
    """Отправка кода подтверждения при регистрации"""
    confirmation_code = generate_code()
    redis_connection = redis.StrictRedis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
    redis_connection.setex(f"confirmation_code:{user.email}",300, confirmation_code)
    logger.info(f"--- CALLING user_created for user={user.id}, code={confirmation_code}")
    user_created.delay(user.id, confirmation_code)
    logger.info(f"--- DONE user_created")


@csrf_exempt
def activate_account(request, user_id, confirmation_code):
    if request.method != 'POST':
        return JsonResponse({"error": "Метод не разрешен"}, status=405)
    
    email = get_object_or_404(User, id=user_id).email
    code_from_request = confirmation_code
    redis_connection = redis.StrictRedis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        db=settings.REDIS_DB
    )
    redis_key = f"confirmation_code:{email}"
    stored_code = redis_connection.get(redis_key)
 
    if not stored_code:
        return JsonResponse({"error": "Код устарел или не существует"}, status=400)
    if stored_code.decode('utf-8') != code_from_request:
        return JsonResponse({"error": "Неверный код подтверждения"}, status=401)

    user = get_object_or_404(User, id=user_id, email=email)
    user.is_active = True
    user.save()
    redis_connection.delete(redis_key)
    return JsonResponse({"message": "Аккаунт успешно активирован"})

def generate_code(length=4):
    """Генерация цифрового кода"""
    return "".join(random.choices(string.digits, k=length))


@csrf_exempt
def password_change_code_func(request, email):
    """Отправка кода для смены пароля"""
    try:
        user = get_object_or_404(User, email=email)
        confirmation_code = generate_code()
        redis_connection = redis.StrictRedis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
        redis_connection.setex(f"confirmation_code_password:{email}", 300, confirmation_code)
        password_change_code.delay(email, confirmation_code)
        return JsonResponse({"message": "Код отправлен"}, status=status.HTTP_200_OK)
    except Exception as e:
        logger.error(f"[PWD CODE] Ошибка: {str(e)}")
        return JsonResponse({"error": "Ошибка при отправке кода"}, status=500)


@csrf_exempt
def confirm_code_change_password(request, email):
    if request.method != "POST":
        return JsonResponse({"error": "Метод не разрешен"}, status=405)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    new_password = data.get("password")
    confirmation_code = data.get("confirmation_code")
    if not new_password or not confirmation_code:
        return JsonResponse(
            {"error": "Должны быть переданы оба поля: password и confirmation_code"},
            status=400
        )

    try:
        user = get_object_or_404(User, email=email)
        redis_connection = redis.StrictRedis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB
        )
        stored_code = redis_connection.get(f"confirmation_code_password:{email}")
        logger.info(f"[PWD RESET] Stored code for {email}: {stored_code}")

        if not (stored_code and stored_code.decode("utf-8") == confirmation_code):
            logger.warning(f"[PWD RESET] Неверный код для {email}")
            return JsonResponse({"error": "Неверный код подтверждения."}, status=401)

        # Инвалидация старых токенов
        invalidate_existing_tokens(user)

        # Смена пароля
        user.set_password(new_password)
        user.save()
        logger.info(f"[PWD RESET] Password for {email} has been saved")

        # Удаляем код из Redis
        redis_connection.delete(f"confirmation_code_password:{email}")
        return JsonResponse({"message": "Пароль успешно изменён."}, status=200)

    except User.DoesNotExist:
        logger.error(f"[PWD RESET] Пользователь не найден: {email}")
        return JsonResponse({"error": "Пользователь не найден."}, status=404)
    except Exception as e:
        logger.error(f"[PWD RESET] Ошибка при смене пароля: {e}")
        return JsonResponse({"error": "Ошибка при смене пароля."}, status=500)

@api_view(['GET'])
def is_showed_instructions(request):
    user = request.user
    logger.info(f"Зашли")
    if request.method == "GET":
        is_showed = user.is_showed_instructions
        logger.info(f"is_showed:{is_showed}")
        if is_showed == False:
            logger.info(f"Не равно True")
            user.is_showed_instructions = True
            user.save()
            return JsonResponse({"is_showed_instructions": is_showed}, status=200)
        else:
            return JsonResponse({"is_showed_instructions": is_showed}, status=200)
