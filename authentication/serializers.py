import string
import secrets
import redis
import random
from django.conf import settings
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .tasks import user_created, user_login_code
from .models import User, AllowedEmail
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from ref.models import Referral
from ref.middleware import ReferralMiddleware


class UserCreateSerializer(serializers.ModelSerializer):
    """Сериализатор для создания пользователя"""

    class Meta:
        model = User
        fields = ["id", "email", "password", "is_active"]

    def validate_email(self, value):
        if not AllowedEmail.objects.filter(email=value).exists():
            raise serializers.ValidationError("Email не разрешён.")
        return value

    def create(self, validated_data):
        user = User(email=validated_data['email'])

        user = super().create(validated_data)
        user.set_password(user.password)
        user.UID = secrets.token_urlsafe(9)
        user.vk_id = "occams.blade"
        user.is_active = False
        user.save()
        
        request = self.context.get("request")
        
        if request:
            referrer_id = request.session.get(ReferralMiddleware.SESSION_KEY_REFERRER_ID)
        
            if referrer_id:
                try:
                    refferer_user = User.objects.get(id=referrer_id)
                    Referral.objects.create(referrer=refferer_user, refferal=user)
                    
                    request.session.pop(ReferralMiddleware.SESSION_KEY_REFERRER_ID, None)
                    request.session.pop(ReferralMiddleware.SESSION_KEY_CODE, None)
                    
                except User.DoesNotExist:
                    pass

        confirmation_code = generate_code() 
        redis_connection = redis.StrictRedis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
        redis_connection.set(f"confirmation_code:{user.email}", confirmation_code, ex=300)
        user_created.delay(user.id, confirmation_code)

        return user

def invalidate_existing_tokens(user):
    OutstandingToken.objects.filter(user=user).delete()

def generate_code(length=4):
    return "".join(random.choices(string.digits, k=length))

class UserLoginSerializer(TokenObtainPairSerializer):
    """Сериализатор для входа в систему"""

    def validate(self, attrs):
        data = super().validate(attrs)
        refresh = self.get_token(self.user)
        access = AccessToken.for_user(self.user)
        data["refresh"] = str(refresh)
        data["access"] = str(access)
        data["id"] = self.user.id
        data["count_of_visit"] = self.user.count_of_visit
        data["is_active"] = self.user.is_active
        data["UID"] = self.user.UID

        if not self.user.is_active:
            confirmation_code = generate_code() 
            redis_connection = redis.StrictRedis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB
            )
            redis_connection.set(f"confirmation_code:{self.user.email}", confirmation_code)
            user_login_code.delay(self.user.id, confirmation_code)

            raise serializers.ValidationError("Аккаунт не активирован. Код повторно отправлен на почту.")

        return data


class UserProfileSerializer(serializers.ModelSerializer):
    """Сериализатор профиля пользователя"""

    class Meta:
        model = User
        fields = ["email", "name"]


class UserSerializer(serializers.ModelSerializer):
    """Сериализатор пользователя"""

    class Meta:
        model = User
        fields = "__all__"
