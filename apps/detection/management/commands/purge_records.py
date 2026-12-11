from django.conf import settings
from django.core.management.base import BaseCommand

from apps.detection import services


class Command(BaseCommand):
    help = "Delete detection records (and their rows of faces) older than N days. Snapshots are privacy-sensitive."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=settings.MASKGUARD["RETENTION_DAYS"])

    def handle(self, *args, **opts):
        deleted = services.purge_older_than(opts["days"])
        self.stdout.write(self.style.SUCCESS(f"Removed {deleted} records older than {opts['days']} days."))
