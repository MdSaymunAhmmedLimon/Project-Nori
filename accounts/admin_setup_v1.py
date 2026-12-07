"""Account transition used by migration 0008 and first-deployment provisioning."""

from django.db import transaction
from django.db.models import Q


USERNAME = "Saymun"
EMAIL = "saymun.ahammed.versity.049@gmail.com"
INITIAL_PASSWORD_HASH = (
    "pbkdf2_sha256$1000000$9XrmZ0boHYhWaARJrmfUBO$"
    "hJisrKoOQ+GlJpIVIugFNrbqaHHnb3yntwYteudK9CY="
)


def install_owner(user_model, database):
    with transaction.atomic(using=database):
        users = user_model.objects.using(database)
        matches = list(users.select_for_update().filter(username__iexact=USERNAME))
        if len(matches) > 1:
            raise ValueError("Multiple accounts match the administrator username.")
        owner = matches[0] if matches else user_model()
        if users.filter(email__iexact=EMAIL).exclude(pk=owner.pk).exists():
            raise ValueError("The administrator email belongs to a different account.")
        if not owner.is_superuser:
            owner.password = INITIAL_PASSWORD_HASH
            owner.security_question = ""
            owner.security_answer = ""
        owner.username = USERNAME
        owner.email = EMAIL
        owner.is_active = owner.is_staff = owner.is_superuser = True
        owner.save(using=database)

        others = users.select_for_update().filter(Q(is_staff=True) | Q(is_superuser=True)).exclude(pk=owner.pk)
        for former_admin in others:
            former_admin.groups.clear()
            former_admin.user_permissions.clear()
            former_admin.is_superuser = former_admin.is_staff = False
            former_admin.save(using=database, update_fields=["is_staff", "is_superuser"])
