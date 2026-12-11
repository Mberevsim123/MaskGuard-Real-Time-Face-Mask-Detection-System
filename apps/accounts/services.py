"""Public API of the accounts module (what other modules may import)."""
from django.contrib.auth import get_user_model


def alert_recipient_emails() -> list[str]:
    User = get_user_model()
    qs = User.objects.filter(is_active=True, notify_on_alert=True).exclude(email="")
    return [u.email for u in qs if u.is_admin_role]
