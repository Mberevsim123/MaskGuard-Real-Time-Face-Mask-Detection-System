from django.dispatch import receiver

from apps.core.events import unmasked_face_detected

from . import services


@receiver(unmasked_face_detected, dispatch_uid="alerts.raise_on_unmasked_face")
def on_unmasked_face(sender, **payload):
    services.raise_alert(**payload)
