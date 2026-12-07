import os
import secrets
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase

from accounts.models import User
from rides.management.commands.bootstrap_admin import INITIAL_PASSWORD_HASH


class BootstrapAdminTests(TestCase):
    @patch.dict(os.environ, {"DJANGO_SUPERUSER_USERNAME": "", "DJANGO_SUPERUSER_EMAIL": "", "DJANGO_SUPERUSER_PASSWORD": ""})
    def test_push_only_deployment(self):
        call_command("bootstrap_admin")
        user = User.objects.get(username="Saymun", is_active=True, is_superuser=True, is_staff=True)
        self.assertEqual(user.password, INITIAL_PASSWORD_HASH)
        user.set_password(secrets.token_urlsafe(30))
        user.save()
        call_command("bootstrap_admin")
        user.refresh_from_db()
        self.assertNotEqual(user.password, INITIAL_PASSWORD_HASH)

    def setUp(self):
        self.credentials = {"DJANGO_SUPERUSER_USERNAME": "owner", "DJANGO_SUPERUSER_EMAIL": "owner@example.test",
                            "DJANGO_SUPERUSER_PASSWORD": secrets.token_urlsafe(30)}

    def test_first_deployment_creates_admin_and_redeploy_preserves_password(self):
        with patch.dict(os.environ, self.credentials):
            call_command("bootstrap_admin")
            user = User.objects.get(username="owner", is_superuser=True, is_staff=True)
            self.assertTrue(user.check_password(self.credentials["DJANGO_SUPERUSER_PASSWORD"]))
            with patch.dict(os.environ, {"DJANGO_SUPERUSER_PASSWORD": "changed"}):
                call_command("bootstrap_admin")
            user.refresh_from_db()
            self.assertTrue(user.check_password(self.credentials["DJANGO_SUPERUSER_PASSWORD"]))

    def test_existing_user_is_never_promoted_by_bootstrap(self):
        user = User.objects.create_user("owner", "ordinary@example.test")
        with patch.dict(os.environ, self.credentials), self.assertRaises(CommandError):
            call_command("bootstrap_admin")
        user.refresh_from_db()
        self.assertFalse(user.is_staff)
