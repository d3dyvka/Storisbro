# ref/middleware.py
from django.utils.deprecation import MiddlewareMixin
from django.contrib.auth import get_user_model

User = get_user_model()

class ReferralMiddleware(MiddlewareMixin):
    """
    Сохраняет реферальный код из GET-параметра _ref в сессии.
    Если код соответствует UID пользователя — также сохраняет id реферера в сессии.
    """
    SESSION_KEY_CODE = 'referral_code'       # строковый код (UID)
    SESSION_KEY_REFERRER_ID = 'referrer_id'  # id реферера

    def process_request(self, request):
        ref_code = request.GET.get('_ref')
        if not ref_code:
            return None

        try:
            request.session[self.SESSION_KEY_CODE] = str(ref_code)
            request.session.modified = True
        except Exception:
            return None

        try:
            ref_user = User.objects.filter(UID=ref_code).only('id').first()
            if ref_user:
                request.session[self.SESSION_KEY_REFERRER_ID] = ref_user.id
                request.session.modified = True
            else:
                request.session.pop(self.SESSION_KEY_REFERRER_ID, None)
        except Exception:
            request.session.pop(self.SESSION_KEY_REFERRER_ID, None)

        return None
