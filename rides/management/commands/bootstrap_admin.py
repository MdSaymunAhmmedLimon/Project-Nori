import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q

from accounts.models import User


INITIAL_PASSWORD_HASH = (
    "pbkdf2_sha256$1000000$9XrmZ0boHYhWaARJrmfUBO$"
    "hJisrKoOQ+GlJpIVIugFNrbqaHHnb3yntwYteudK9CY="
)


class Command(BaseCommand):
    help = "Provision the first administrator during deployment."

    def handle(self, *args, **options):
        admins = User.objects.filter(is_superuser=True, is_staff=True, is_active=True)
        if admins.exists():
            return
        username = os.getenv("DJANGO_SUPERUSER_USERNAME", "").strip() or "Saymun"
        email = User.objects.normalize_email(os.getenv("DJANGO_SUPERUSER_EMAIL", ""))
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD")
        if username == "Saymun":
            email = email or "saymun@bootstrap.invalid"
        elif not (email and password):
            raise CommandError("Supply an email and password for a custom administrator.")
        user = User(username=username, email=email, is_superuser=True, is_staff=True)
        if User.objects.filter(Q(username__iexact=username) | Q(email__iexact=email)).exists():
            raise CommandError("Choose a new administrator identity. The username or email is already registered.")
        try:
            user.full_clean(exclude=["password"])
            if password:
                validate_password(password, user)
                user.set_password(password)
            else:
                user.password = INITIAL_PASSWORD_HASH
            with transaction.atomic():
                user.save(force_insert=True)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from None
        except IntegrityError:
            if not admins.filter(username=username, email=email).exists():
                raise CommandError("Administrator creation conflicted with an existing account.") from None
