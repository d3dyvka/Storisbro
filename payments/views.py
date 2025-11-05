import logging
import hashlib
from django.utils import timezone
from django.http import JsonResponse
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.parsers import JSONParser
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.permissions import IsAuthenticated
from .models import AppForPayments
from .serializers import AppForPaymentsSerializer

logger = logging.getLogger(__name__)

from decimal import Decimal

@api_view(['GET', 'POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def create_withdrawal_request(request):
    user = request.user

    if request.method == "GET":
        logger.debug("[WITHDRAWAL] Обрабатываем GET - список заявок")
        qs = AppForPayments.objects.filter(user=user).order_by('-created_at')
        results = []
        for app in qs:
            results.append({
                "id": app.id,
                "details": app.details,
                "created_at": app.created_at.strftime("%d-%m-%Y") if app.created_at else None,
                "amount": str(app.amount) if app.amount is not None else None,
                "status": app.status,
            })
        return JsonResponse({"results": results}, status=200)

    # POST
    if request.method == "POST":
        try:
            data = JSONParser().parse(request)
        except Exception as e:
            logger.exception("[WITHDRAWAL] Ошибка парсинга JSON")
            return JsonResponse({'error': 'Некорректный JSON'}, status=400)

        amount = data.get('amount')
        card_number = data.get('card_number')

        logger.debug(f"[WITHDRAWAL] Переданные данные: amount={amount}, card_number_present={bool(card_number)}")

        if amount is None or card_number is None:
            logger.warning(f"[WITHDRAWAL] Пользователь {user.id} не указал сумму или реквизиты.")
            return JsonResponse({'error': 'Не указаны сумма или реквизиты.'}, status=400)

        try:
            amount = float(amount)
        except (TypeError, ValueError):
            logger.warning(f"[WITHDRAWAL] Пользователь {user.id} указал неверный формат суммы: {amount}")
            return JsonResponse({'error': 'Неверный формат суммы.'}, status=400)

        if amount <= 0:
            logger.warning(f"[WITHDRAWAL] Пользователь {user.id} указал неположительную сумму: {amount}")
            return JsonResponse({'error': 'Сумма должна быть положительной.'}, status=400)

        available = user.replenishment_amount - user.withdrawal_amount
        if amount > available:
            logger.warning(f"[WITHDRAWAL] Пользователь {user.id} запросил {amount}, но доступно {available}.")
            return JsonResponse({'error': 'Недостаточно средств.'}, status=400)

        # безопасное сохранение: маска + hash, не сохраняем plain card_number
        details_hash = hashlib.sha256(card_number.encode('utf-8')).hexdigest()

        user.replenishment_amount -= Decimal(str(amount))
        user.save(update_fields=['replenishment_amount'])
        amount = float(amount) * 0.8

        app = AppForPayments.objects.create(
            user=user,
            amount=amount,
            details=card_number,
            details_hash=details_hash,
            status='pending'
        )
        
        app.refresh_from_db()
        # обновляем поле withdrawal_amount у пользователя
        user.withdrawal_amount += Decimal(str(amount))
        user.save(update_fields=['withdrawal_amount'])

        logger.info(f"[WITHDRAWAL] Создана заявка #{app.id} для user {user.id} amount={amount}")
        response_payload = {
    "id": app.id,
    "details": app.details,
    "created_at": app.created_at.strftime("%d-%m-%Y") if getattr(app, "created_at", None) else None,
    "amount": str(app.amount) if getattr(app, "amount", None) is not None else None,
    "status": app.status,
} 
        return JsonResponse(response_payload, status=201)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def user_balance(request):
    user = request.user
    if request.method == "GET":
        amount = user.replenishment_amount
        return JsonResponse({"balance": amount}, status=200)
