import secrets

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_safe


@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        key = f"nori:readiness:{secrets.token_hex(16)}"
        try:
            cache.set(key, "ok", timeout=30)
            if cache.get(key) != "ok":
                raise RuntimeError("Cache round trip failed.")
        finally:
            cache.delete(key)
    except Exception:
        response = JsonResponse({"status":"unavailable"}, status=503)
        response["Retry-After"] = "10"
        return response
    return JsonResponse({"status":"ok"})


@require_safe
def live(request):
    """Process liveness, separate from database readiness at /health/."""
    return JsonResponse({"status": "ok"})
