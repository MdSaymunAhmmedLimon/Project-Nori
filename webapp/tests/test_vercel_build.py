"""Failed preflight checks must stop before touching the deployed schema."""

import os
from unittest.mock import call, patch

from django.test import SimpleTestCase

from scripts import vercel_build


class VercelBuildTests(SimpleTestCase):
    def run_build(self):
        with patch.dict(os.environ), patch("django.setup"):
            vercel_build.main()

    def test_validates_services_and_migration_files_before_migrating(self):
        with patch("django.core.management.call_command") as command, patch("django.core.cache.cache") as cache:
            cache.get.return_value = "ok"
            self.run_build()
            self.assertEqual(command.call_args_list, [
                call("check", deploy=True, fail_level="WARNING"),
                call("makemigrations", check=True, dry_run=True, interactive=False),
                call("migrate", interactive=False),
                call("migrate", check=True, interactive=False),
                call("bootstrap_admin"),
            ])
            cache.delete.assert_called_once()

    def test_missing_migrations_stop_before_service_writes(self):
        with patch("django.core.management.call_command", side_effect=[None, SystemExit(1)]) as command, patch("django.core.cache.cache") as cache:
            with self.assertRaises(SystemExit):
                self.run_build()
            self.assertEqual(command.call_count, 2)
            cache.set.assert_not_called()

    def test_unavailable_cache_stops_before_database_migration(self):
        with patch("django.core.management.call_command") as command, patch("django.core.cache.cache") as cache:
            cache.get.return_value = None
            with self.assertRaisesRegex(RuntimeError, "Redis cache failed"):
                self.run_build()
            self.assertNotIn("migrate", [item.args[0] for item in command.call_args_list])
            cache.delete.assert_called_once()
