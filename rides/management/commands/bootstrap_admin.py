from django.core.management.base import BaseCommand
from django.db import DEFAULT_DB_ALIAS

from accounts.admin_setup_v1 import install_owner
from accounts.models import User


class Command(BaseCommand):
    help = "Provision Saymun when a deployment has no active superuser."

    def handle(self, *args, **options):
        if not User.objects.filter(is_superuser=True, is_staff=True, is_active=True).exists():
            install_owner(User, DEFAULT_DB_ALIAS)
