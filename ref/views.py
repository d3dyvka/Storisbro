from rest_framework import generics, permissions
from .serializers import UserRegisterSerializer
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from .models import Referral
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

class UserRegisterAPIView(generics.CreateAPIView):
    serializer_class = UserRegisterSerializer
    permission_classes = [permissions.AllowAny]

class ReferralLinkAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        uid = request.user.UID
        referral_link = f"https://storisbro.com/?_ref={uid}"
        return Response({"referral_link": referral_link})
