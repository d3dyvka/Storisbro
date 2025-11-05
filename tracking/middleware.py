from django.utils import timezone
from .models import DailyVisits

class DailyVisitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        today = timezone.now().date()

        if request.user.is_authenticated:
            if not DailyVisits.objects.filter(user=request.user, date=today).exists():
                DailyVisits.objects.create(user=request.user)
        else:
            session_key = request.session.session_key

            if not session_key:
                request.session.create()
                session_key = request.session.session_key

            if session_key and not DailyVisits.objects.filter(session_key=session_key, date=today).exists():
                DailyVisits.objects.create(session_key=session_key)

        response = self.get_response(request)
        return response

