# Architecture: modular monolith

One deployable Django project; each module owns its models, views, templates and static files, and exposes a small
`services.py` as its only public API.

```
                 ┌────────────┐
                 │ dashboard  │  read-only composition
                 └─┬───┬───┬──┘
        ┌──────────┘   │   └──────────┐
   ┌────▼────┐   ┌─────▼────┐   ┌─────▼────┐
   │detection│   │  alerts  │   │ modelops │
   └────┬────┘   └─────┬────┘   └─────┬────┘
        │ analyze()    │ recipients   │ build_engine()
   ┌────▼────────┐ ┌───▼──────┐       │
   │   engines   │◄┼──────────┼───────┘
   └─────────────┘ │ accounts │
                   └──────────┘
   core: contracts (FaceResult, DetectionOutput, errors), events, imaging, permissions
```

| Module | Cohesive responsibility | Public API |
|---|---|---|
| core | shared contracts, domain event, permissions | `contracts`, `events` |
| accounts | users, roles, login/register | `services.alert_recipient_emails()` |
| engines | local CPU model + external API behind one interface; config; failover | `services.analyze/status/test_engine/build_engine` |
| detection | sessions, sampled records, live + upload flows, history, CSV | `services.*` summaries |
| alerts | alert lifecycle, cooldown, notification | `services.summary/open_count` |
| modelops | dataset split, augmentation, training, evaluation, requirement report | `services.requirements_report` |
| dashboard | KPIs and charts | none (leaf) |

## Low coupling
* **Events, not calls**: `detection` publishes `unmasked_face_detected`; `alerts` subscribes. Neither imports the other.
* **No cross-module tables**: `Alert.session_id` is a plain integer; detection data is read by others only through services.
* **Ports and adapters**: `InferenceEngine` (core contract) is implemented by `LocalMobileNetV2Engine` and `ExternalAPIEngine`. Adapters, detectors, augmentation, metrics and training do not import Django, so they are unit-tested without it.
* `tests/unit/test_architecture.py` fails the build if a module imports another module's non-public layer or a forbidden direction.

## Request flow (live)
browser frame → `detection.api_frame` → `engines.services.analyze` (active engine → fallback if it fails, 30 s circuit breaker) →
threshold filter → JSON to browser (boxes drawn client-side) → every 2 s a sampled `DetectionRecord` + `DetectedFace` rows →
if unmasked: event → `alerts` (cooldown, snapshot reuse, optional email).
