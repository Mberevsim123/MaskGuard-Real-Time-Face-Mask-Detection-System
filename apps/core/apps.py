from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _tune_sqlite(sender, connection, **kwargs):
    """WAL lets live-monitoring writes and dashboard reads happen concurrently."""
    if connection.vendor != "sqlite":
        return
    cursor = connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=20000;")


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"

    def ready(self):
        connection_created.connect(_tune_sqlite, dispatch_uid="maskguard_sqlite_pragmas")
