"""Domain events. Publishers and subscribers only share this file, not each other."""
from django.dispatch import Signal

# Sent by `detection` whenever a sampled frame contains at least one unmasked face.
# kwargs: session_id, user_id, location, engine, face_count, unmasked_count,
#         max_confidence, snapshot_name (media-relative path or ""), detected_at
unmasked_face_detected = Signal()
