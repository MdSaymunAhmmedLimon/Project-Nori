from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase

from accounts.admin_setup_v1 import EMAIL, INITIAL_PASSWORD_HASH, install_owner
from accounts.models import User


class BootstrapAdminTests(TestCase):
    def test_first_deployment_and_later_delegation(self):
        call_command("bootstrap_admin")
        owner = User.objects.get(username="Saymun", email=EMAIL, is_superuser=True, is_staff=True)
        self.assertEqual(owner.password, INITIAL_PASSWORD_HASH)
        owner.set_unusable_password()
        owner.save()
        delegate = User.objects.create_user("delegate", "delegate@example.test", is_staff=True)
        call_command("bootstrap_admin")
        owner.refresh_from_db()
        delegate.refresh_from_db()
        self.assertFalse(owner.has_usable_password())
        self.assertTrue(delegate.is_staff)

    def test_existing_accounts_transition(self):
        former = User.objects.create_superuser("previous", "old@example.test", "old-password")
        former.groups.add(Group.objects.create(name="Managers"))
        former.user_permissions.add(Permission.objects.get(codename="change_user"))
        owner = User.objects.create_user("saymun", "user@example.test", "old-password", security_answer="old")
        install_owner(User, "default")
        owner.refresh_from_db()
        former.refresh_from_db()
        self.assertEqual((owner.username, owner.email, owner.password), ("Saymun", EMAIL, INITIAL_PASSWORD_HASH))
        self.assertTrue(owner.is_staff and owner.is_superuser)
        self.assertEqual(owner.security_answer, "")
        self.assertFalse(former.is_staff or former.is_superuser or former.groups.exists() or former.user_permissions.exists())
        self.assertTrue(former.is_active)

    def test_email_collision_preserves_accounts(self):
        former = User.objects.create_superuser("old", EMAIL, "old-password")
        with self.assertRaises(ValueError):
            install_owner(User, "default")
        former.refresh_from_db()
        self.assertTrue(former.is_superuser)
        self.assertFalse(User.objects.filter(username="Saymun").exists())
