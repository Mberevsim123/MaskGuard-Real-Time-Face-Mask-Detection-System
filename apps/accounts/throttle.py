"""Tiny login brute-force guard backed by Django's cache."""
from django.core.cache import cache

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 300


def _key(request, username: str) -> str:
    ip = request.META.get("REMOTE_ADDR", "unknown")
    return f"login-fail:{ip}:{(username or '').strip().lower()}"


def is_locked(request, username: str) -> bool:
    return cache.get(_key(request, username), 0) >= MAX_ATTEMPTS


def record_failure(request, username: str) -> None:
    key = _key(request, username)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, WINDOW_SECONDS)


def clear(request, username: str) -> None:
    cache.delete(_key(request, username))
