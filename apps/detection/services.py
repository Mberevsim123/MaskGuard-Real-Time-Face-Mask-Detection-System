"""Public API of the detection module.

Write side: start_session / analyze_frame / analyze_upload / end_session
Read side (used by dashboard): compliance_summary / daily_trend / hourly_violations /
                               performance_summary / recent_records
"""
from __future__ import annotations

import time
from datetime import timedelta

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db.models import Avg, Count, F, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.utils import timezone

from apps.core.contracts import DetectionOutput, MaskLabel
from apps.core.events import unmasked_face_detected
from apps.core.imaging import encode_jpeg
from apps.engines import services as engines

from .annotate import draw_annotations
from .models import DetectedFace, DetectionRecord, DetectionSession

STATE_TTL = 3600


# ------------------------------------------------------------------ write side
def start_session(user, source: str, location: str = "") -> DetectionSession:
    if source == DetectionSession.Source.LIVE:  # tidy up runs whose browser tab was closed
        for stale in DetectionSession.objects.filter(user=user, source=source, ended_at__isnull=True):
            end_session(stale)
    return DetectionSession.objects.create(user=user, source=source, location=(location.strip() or "Unspecified")[:120])


def _state_key(session_id: int) -> str:
    return f"detection:live-state:{session_id}"


def _fresh_state() -> dict:
    return {"frames": 0, "faces": 0, "fallback": 0, "lat_sum": 0.0, "last_flush": 0.0, "last_comp": None,
            "d_frames": 0, "d_faces": 0, "d_fallback": 0}


def _persist_record(session, output: DetectionOutput, annotated_source, name: str, with_image: bool) -> DetectionRecord:
    record = DetectionRecord.objects.create(
        session=session, source_name=name[:255], engine=output.engine,
        face_count=len(output.faces), masked_count=output.masked_count,
        unmasked_count=output.unmasked_count, latency_ms=output.latency_ms,
    )
    DetectedFace.objects.bulk_create([
        DetectedFace(record=record, label=f.label.value, confidence=f.confidence,
                     x=f.box.x, y=f.box.y, width=f.box.w, height=f.box.h)
        for f in output.faces
    ])
    if with_image and annotated_source is not None:
        jpeg = encode_jpeg(draw_annotations(annotated_source, output.faces), 85)
        record.image.save(f"{record.pk}.jpg", ContentFile(jpeg), save=True)
    return record


def _flush_counters(session_id: int, state: dict, engine_kind: str) -> None:
    avg = state["lat_sum"] / state["frames"] if state["frames"] else 0.0
    DetectionSession.objects.filter(pk=session_id).update(
        frames_processed=F("frames_processed") + state["d_frames"],
        faces_detected=F("faces_detected") + state["d_faces"],
        fallback_frames=F("fallback_frames") + state["d_fallback"],
        avg_latency_ms=avg,
        engine=engine_kind,
    )
    state["d_frames"] = state["d_faces"] = state["d_fallback"] = 0


def analyze_frame(session: DetectionSession, image_bgr: np.ndarray) -> dict:
    """Live path: analyse, answer immediately, persist only a throttled sample."""
    output = engines.analyze(image_bgr)
    now = time.time()
    interval = settings.MASKGUARD["LIVE_LOG_INTERVAL_SECONDS"]
    key = _state_key(session.pk)
    state = cache.get(key) or _fresh_state()

    state["frames"] += 1
    state["d_frames"] += 1
    state["faces"] += len(output.faces)
    state["d_faces"] += len(output.faces)
    state["lat_sum"] += output.latency_ms
    if output.fallback_used:
        state["fallback"] += 1
        state["d_fallback"] += 1

    composition = (output.masked_count, output.unmasked_count)
    elapsed = now - state["last_flush"]
    changed = bool(output.faces) and composition != state["last_comp"] and elapsed >= 1.0
    alert_raised = False

    if elapsed >= interval or changed:
        record = None
        if output.faces:
            record = _persist_record(session, output, image_bgr, "Live frame", with_image=output.unmasked_count > 0)
            state["last_comp"] = composition
        _flush_counters(session.pk, state, output.engine)
        state["last_flush"] = now
        if record is not None and output.unmasked_count > 0:
            alert_raised = True
            unmasked_face_detected.send(
                sender=__name__,
                session_id=session.pk,
                user_id=session.user_id,
                location=session.location,
                engine=output.engine,
                face_count=len(output.faces),
                unmasked_count=output.unmasked_count,
                max_confidence=max(f.confidence for f in output.faces if f.label is MaskLabel.WITHOUT_MASK),
                snapshot_name=record.image.name if record.image else "",
                detected_at=record.created_at,
            )
    cache.set(key, state, STATE_TTL)
    payload = output.to_dict()
    payload["alert"] = output.unmasked_count > 0
    payload["alert_logged"] = alert_raised
    return payload


def analyze_upload(session: DetectionSession, name: str, image_bgr: np.ndarray) -> DetectionRecord:
    """Static-image path: always persisted, always annotated."""
    output = engines.analyze(image_bgr)
    record = _persist_record(session, output, image_bgr, name, with_image=True)
    DetectionSession.objects.filter(pk=session.pk).update(
        frames_processed=F("frames_processed") + 1, faces_detected=F("faces_detected") + len(output.faces),
        fallback_frames=F("fallback_frames") + (1 if output.fallback_used else 0), engine=output.engine,
    )
    if output.unmasked_count > 0:
        unmasked_face_detected.send(
            sender=__name__, session_id=session.pk, user_id=session.user_id, location=session.location,
            engine=output.engine, face_count=len(output.faces), unmasked_count=output.unmasked_count,
            max_confidence=max(f.confidence for f in output.faces if f.label is MaskLabel.WITHOUT_MASK),
            snapshot_name=record.image.name, detected_at=record.created_at,
        )
    return record


def end_session(session: DetectionSession, avg_fps: float = 0.0) -> None:
    key = _state_key(session.pk)
    state = cache.get(key)
    if state:
        _flush_counters(session.pk, state, session.engine)
        cache.delete(key)
    DetectionSession.objects.filter(pk=session.pk, ended_at__isnull=True).update(
        ended_at=timezone.now(), avg_fps=max(0.0, min(float(avg_fps), 240.0)),
    )


# ------------------------------------------------------------------ read side
def _since(days: int):
    return timezone.now() - timedelta(days=days)


def compliance_summary(days: int = 14) -> dict:
    faces = DetectedFace.objects.filter(record__created_at__gte=_since(days))
    agg = faces.aggregate(
        total=Count("id"),
        masked=Count("id", filter=Q(label="with_mask")),
        unmasked=Count("id", filter=Q(label="without_mask")),
    )
    total, masked = agg["total"] or 0, agg["masked"] or 0
    return {
        "days": days,
        "total_faces": total,
        "masked": masked,
        "unmasked": agg["unmasked"] or 0,
        "compliance_rate": (masked / total) if total else None,
        "records": DetectionRecord.objects.filter(created_at__gte=_since(days)).count(),
    }


def daily_trend(days: int = 14) -> list[dict]:
    rows = (
        DetectedFace.objects.filter(record__created_at__gte=_since(days))
        .annotate(day=TruncDate("record__created_at"))
        .values("day")
        .annotate(masked=Count("id", filter=Q(label="with_mask")), unmasked=Count("id", filter=Q(label="without_mask")))
        .order_by("day")
    )
    by_day = {r["day"]: r for r in rows}
    today = timezone.localdate()
    result = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        row = by_day.get(day)
        result.append({"date": day.isoformat(), "masked": row["masked"] if row else 0, "unmasked": row["unmasked"] if row else 0})
    return result


def hourly_violations(days: int = 14) -> list[int]:
    rows = (
        DetectedFace.objects.filter(record__created_at__gte=_since(days), label="without_mask")
        .annotate(hour=ExtractHour("record__created_at"))
        .values("hour")
        .annotate(n=Count("id"))
    )
    buckets = [0] * 24
    for r in rows:
        if r["hour"] is not None:
            buckets[int(r["hour"])] = r["n"]
    return buckets


def performance_summary(days: int = 14) -> dict:
    live = DetectionSession.objects.filter(started_at__gte=_since(days), frames_processed__gt=0)
    agg = live.aggregate(fps=Avg("avg_fps", filter=Q(avg_fps__gt=0)), latency=Avg("avg_latency_ms"),
                         frames=Sum("frames_processed"), fallback=Sum("fallback_frames"))
    return {
        "avg_fps": agg["fps"], "avg_latency_ms": agg["latency"],
        "frames": agg["frames"] or 0, "fallback_frames": agg["fallback"] or 0,
        "sessions": DetectionSession.objects.filter(started_at__gte=_since(days)).count(),
    }


def recent_records(limit: int = 6):
    return DetectionRecord.objects.select_related("session").order_by("-created_at")[:limit]


def purge_older_than(days: int) -> int:
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = DetectionRecord.objects.filter(created_at__lt=cutoff).delete()
    DetectionSession.objects.filter(started_at__lt=cutoff, records__isnull=True).delete()
    return deleted
