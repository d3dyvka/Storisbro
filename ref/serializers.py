from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import Referral
from django.db import transaction, IntegrityError
import secrets

User = get_user_model()

def generate_uid():
     while True:
        uid = secrets.token_urlsafe(8)
        if not User.objects.filter(UID=uid).exists():
            return uid
        
class UserRegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=True)
    referrer_code = serializers.CharField(write_only=True, required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = User
        fields = ('username', 'email', 'password', 'name', 'referrer_code')
    
    @transaction.atomic
    def create(self, validated_data):
        referrer_code_from_body = validated_data.pop('referrer_code', None)
        
        validated_data['UID'] = generate_uid()
        
        user = User.objects.create_user(**validated_data)

        request = self.context.get('request')
        logger.info("Serializer create() called, request present? %s", bool(request))
        referrer = None

        if referrer_code_from_body:
            referrer = User.objects.filter(UID=referrer_code_from_body).first()
        elif request:
            logger.info("Session keys: %s", dict(request.session.items()))
            ref_id = request.session.get('referrer_id')
            logger.info("referrer_id from session: %s", referrer_id)
            if ref_id:
                referrer = User.objects.filter(id=ref_id).first()
            else:
                code_from_session = request.session.get('referral_code')
                if code_from_session:
                    referrer = User.objects.filter(UID=code_from_session).first()

        if referrer and referrer.id != user.id:
            try:
                Referral.objects.create(referrer=referrer, referral=user)
                
                if request:
                    request.session.pop('referral_code', None)
                    request.session.pop('referrer_id', None)
            except IntegrityError:
                pass

        return user
