from rest_framework.permissions import BasePermission


class IsDriver(BasePermission):
    message = "This endpoint is available to riders only."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.role == "DRIVER")
