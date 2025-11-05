from rest_framework.views import APIView
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from communities.models import CommunityModel
from communities.serializers import CommunityModelSerializer
from .services import check_link_in_community, get_count_links
from .tasks import run_patch_task_button
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404  # Добавлено для удобства
from django.http import JsonResponse
from rest_framework import status
from authentication.models import User
from rest_framework.decorators import api_view

from django.db.models.signals import post_save
from django.dispatch import receiver
from authentication.models import User  # Убедитесь, что импортирована модель User
from django.db import transaction
import json
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from .tasks import run_patch_task_button
from commission.services import add_link_to_all_communities, join_storisbro
from django.contrib.auth import get_user_model


User = get_user_model()


@csrf_exempt
def low_commission(request, user_id):
    try:
        run_patch_task_button.delay(user_id)
        return JsonResponse({'message': 'Проверка запущена'})
    except Exception as e:
        return JsonResponse({'message': 'Ошибка при запуске задачи', 'error': str(e)}, status=500)

@csrf_exempt
def add_link(request, user_id):
    try:
        if request.method != "POST":
            return JsonResponse({'error': 'Method not allowed'}, status=405)
        payload = json.loads(request.body.decode('utf-8'))
        link = payload.get('link')
        if not link:
            return JsonResponse({'error': 'link required'}, status=400)

        user = get_object_or_404(User, id=user_id)
        results = add_link_to_all_communities(user, link)
        return JsonResponse({'results': results})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@csrf_exempt
def subscribe_storisbro(request, user_id):
    try:
        user = get_object_or_404(User, id=user_id)
        ok = join_storisbro(user)
        return JsonResponse({'subscribed': ok})

    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@api_view(["GET"])
def get_count_user_links(request, user_id):
    try:
        if request.method != "GET":
            return JsonResponse({'error': 'Method not allowed'}, status=405)
        check_link = request.GET.get('check_link')
        if not check_link:
            return JsonResponse({'error': 'link required'}, status=400)
        user = get_object_or_404(User, id=user_id)
        result = get_count_links(user, check_link)
        return JsonResponse({'results': result})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

