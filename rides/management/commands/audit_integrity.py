from django.apps import apps
from django.core.management.base import BaseCommand, CommandError

from rides.integrity import inspect_integrity


class Command(BaseCommand):
    help = "Check saved places, coupon codes, reservations and stop ordering without modifying data."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        issues = inspect_integrity(apps, options["database"])
        if issues:
            raise CommandError("\n".join(issues) + "\nResolve the listed records before migrating. No data was changed.")
        self.stdout.write(self.style.SUCCESS("Integrity audit passed: no conflicting records found."))
