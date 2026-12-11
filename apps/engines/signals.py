from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import EngineSelection, ExternalEngineConfig, LocalEngineConfig


@receiver(post_save, sender=EngineSelection)
@receiver(post_save, sender=LocalEngineConfig)
@receiver(post_save, sender=ExternalEngineConfig)
def _invalidate(sender, **kwargs):
    from . import services

    services.invalidate_cache()
