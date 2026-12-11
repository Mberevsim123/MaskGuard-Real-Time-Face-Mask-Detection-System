from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse


class LoginRequiredMiddleware:
    """Everything except the exempt prefixes needs a signed-in user (secure by default)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated and not self._exempt(request.path):
            if "/api/" in request.path or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"error": "Authentication required."}, status=401)
            return redirect_to_login(request.get_full_path())
        return self.get_response(request)

    @staticmethod
    def _exempt(path: str) -> bool:
        return path.startswith(tuple(settings.LOGIN_EXEMPT_PREFIXES))
