"""Run with: python manage.py test tests.integration"""
from unittest import mock

import numpy as np
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.alerts.models import Alert
from apps.core.contracts import BoundingBox, DetectionOutput, EngineUnavailable, FaceResult, MaskLabel
from apps.core.imaging import encode_jpeg
from apps.detection.models import DetectedFace, DetectionRecord, DetectionSession
from apps.engines import services as engines
from apps.engines.models import EngineSelection, ExternalEngineConfig

User = get_user_model()


class ExternalEnvironmentConfigTests(TestCase):
    @mock.patch.dict("os.environ", {
        "ROBOFLOW_API_URL": "https://serverless.roboflow.com",
        "ROBOFLOW_MODEL_ID": "mask-detector/3",
        "EXTERNAL_API_KEY": "test-key",
    })
    def test_roboflow_env_builds_external_endpoint(self):
        config = ExternalEngineConfig(endpoint_url="https://saved.example/detector")

        settings = engines._external_settings(config)

        self.assertEqual(settings.endpoint_url, "https://serverless.roboflow.com/mask-detector/3")
        self.assertEqual(settings.api_key, "test-key")
        self.assertEqual(settings.auth_mode, "bearer")
        self.assertEqual(settings.request_mode, "base64_body")


def fake_output(unmasked=1, masked=1):
    faces = [FaceResult(BoundingBox(10, 10, 50, 50), MaskLabel.WITH_MASK, 0.97) for _ in range(masked)]
    faces += [FaceResult(BoundingBox(80, 10, 50, 50), MaskLabel.WITHOUT_MASK, 0.91) for _ in range(unmasked)]
    return DetectionOutput(faces=faces, engine="local", latency_ms=12.0, frame_width=320, frame_height=240)


def jpeg_upload():
    return SimpleUploadedFile("frame.jpg", encode_jpeg(np.zeros((240, 320, 3), np.uint8)), content_type="image/jpeg")


class AuthTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_anonymous_is_redirected_to_login(self):
        resp = self.client.get(reverse("dashboard:index"))
        self.assertRedirects(resp, f"{reverse('accounts:login')}?next=/", fetch_redirect_response=False)

    def test_api_returns_401_json_for_anonymous(self):
        self.assertEqual(self.client.post(reverse("detection:api_frame")).status_code, 401)

    def test_register_creates_operator_and_signs_in(self):
        resp = self.client.post(reverse("accounts:register"), {
            "username": "ada", "first_name": "Ada", "last_name": "Obi", "email": "ada@example.com",
            "organization": "Clinic", "password1": "S7rong-pass!x", "password2": "S7rong-pass!x"})
        self.assertRedirects(resp, reverse("dashboard:index"))
        user = User.objects.get(username="ada")
        self.assertEqual(user.role, "operator")
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 200)

    def test_duplicate_email_rejected(self):
        User.objects.create_user("a", "dup@example.com", "pw12345!x")
        resp = self.client.post(reverse("accounts:register"), {
            "username": "b", "first_name": "B", "last_name": "B", "email": "DUP@example.com",
            "password1": "S7rong-pass!x", "password2": "S7rong-pass!x"})
        self.assertContains(resp, "already exists")

    def test_login_lockout_after_repeated_failures(self):
        User.objects.create_user("lock", "l@example.com", "right-pass-1!")
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {"username": "lock", "password": "wrong"})
        resp = self.client.post(reverse("accounts:login"), {"username": "lock", "password": "right-pass-1!"})
        self.assertContains(resp, "Too many failed")

    def test_operator_cannot_open_engine_settings_but_admin_can(self):
        User.objects.create_user("op", "op@example.com", "pw12345!x")
        User.objects.create_superuser("root", "root@example.com", "pw12345!x")
        self.client.login(username="op", password="pw12345!x")
        self.assertEqual(self.client.get(reverse("engines:settings")).status_code, 403)
        self.client.login(username="root", password="pw12345!x")
        self.assertEqual(self.client.get(reverse("engines:settings")).status_code, 200)


class LiveDetectionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("op", "op@example.com", "pw12345!x")
        self.client.login(username="op", password="pw12345!x")

    def _start(self):
        return self.client.post(reverse("detection:api_session_start"), {"location": "Gate 1"}).json()["session_id"]

    @mock.patch("apps.detection.services.engines.analyze", return_value=fake_output())
    def test_unmasked_frame_persists_record_and_raises_single_alert(self, _):
        sid = self._start()
        r1 = self.client.post(reverse("detection:api_frame"), {"session_id": sid, "frame": jpeg_upload()})
        self.assertEqual(r1.status_code, 200)
        body = r1.json()
        self.assertTrue(body["alert"])
        self.assertEqual({f["color"] for f in body["faces"]}, {"#1E8E5A", "#D6322F"})
        self.assertEqual(DetectionRecord.objects.count(), 1)
        self.assertEqual(DetectedFace.objects.count(), 2)
        self.assertEqual(Alert.objects.count(), 1)
        self.assertEqual(Alert.objects.get().location, "Gate 1")
        self.client.post(reverse("detection:api_frame"), {"session_id": sid, "frame": jpeg_upload()})
        self.assertEqual(Alert.objects.count(), 1)  # throttled sampling + cooldown

    @mock.patch("apps.detection.services.engines.analyze", return_value=fake_output(unmasked=0))
    def test_compliant_frame_raises_no_alert(self, _):
        sid = self._start()
        self.client.post(reverse("detection:api_frame"), {"session_id": sid, "frame": jpeg_upload()})
        self.assertEqual(Alert.objects.count(), 0)

    @mock.patch("apps.detection.services.engines.analyze", side_effect=EngineUnavailable("model missing"))
    def test_engine_failure_returns_503_json(self, _):
        sid = self._start()
        resp = self.client.post(reverse("detection:api_frame"), {"session_id": sid, "frame": jpeg_upload()})
        self.assertEqual(resp.status_code, 503)
        self.assertIn("model missing", resp.json()["error"])

    def test_cannot_use_another_users_session(self):
        other = User.objects.create_user("x", "x@example.com", "pw12345!x")
        session = DetectionSession.objects.create(user=other, source="live")
        resp = self.client.post(reverse("detection:api_frame"), {"session_id": session.pk, "frame": jpeg_upload()})
        self.assertEqual(resp.status_code, 404)

    @mock.patch("apps.detection.services.engines.analyze", return_value=fake_output())
    def test_end_session_flushes_counters(self, _):
        sid = self._start()
        self.client.post(reverse("detection:api_frame"), {"session_id": sid, "frame": jpeg_upload()})
        self.client.post(reverse("detection:api_session_end", args=[sid]), {"avg_fps": "21.5"})
        s = DetectionSession.objects.get(pk=sid)
        self.assertEqual(s.frames_processed, 1)
        self.assertAlmostEqual(s.avg_fps, 21.5)
        self.assertIsNotNone(s.ended_at)


class AlertWorkflowTests(TestCase):
    def test_acknowledge_then_resolve(self):
        User.objects.create_user("op", "op@example.com", "pw12345!x")
        self.client.login(username="op", password="pw12345!x")
        alert = Alert.objects.create(session_id=1, engine="local", location="Gate")
        self.client.post(reverse("alerts:transition", args=[alert.pk]), {"action": "acknowledge", "note": "On it"})
        alert.refresh_from_db()
        self.assertEqual((alert.status, alert.note), ("acknowledged", "On it"))
        self.client.post(reverse("alerts:transition", args=[alert.pk]), {"action": "resolve"})
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")


class DashboardTests(TestCase):
    def test_dashboard_and_api_render_with_no_data(self):
        User.objects.create_user("op", "op@example.com", "pw12345!x")
        self.client.login(username="op", password="pw12345!x")
        self.assertContains(self.client.get(reverse("dashboard:index")), "No detections yet")
        data = self.client.get(reverse("dashboard:api_summary"), {"days": 7}).json()
        self.assertEqual(len(data["trend"]), 7)
        self.assertEqual(len(data["hourly_violations"]), 24)
        for name in ("modelops:overview", "detection:history", "alerts:list", "detection:live", "detection:analyze"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


class FailoverTests(TestCase):
    def setUp(self):
        engines.invalidate_cache()
        engines._engines.clear()

    def test_falls_back_to_other_engine_when_active_fails(self):
        class Boom:
            kind = "local"
            def analyze(self, img): raise EngineUnavailable("no model")

        class Fine:
            kind = "external"
            def analyze(self, img): return fake_output().faces

        with mock.patch.object(engines, "_build_local", return_value=(Boom(), "")), \
             mock.patch.object(engines, "_build_external", return_value=(Fine(), "")):
            out = engines.analyze(np.zeros((100, 100, 3), np.uint8))
        self.assertEqual(out.engine, "external")
        self.assertTrue(out.fallback_used)
        self.assertIn("no model", out.notice)

    def test_no_fallback_raises(self):
        sel = EngineSelection.load(); sel.fallback_enabled = False; sel.save()

        class Boom:
            kind = "local"
            def analyze(self, img): raise EngineUnavailable("no model")

        with mock.patch.object(engines, "_build_local", return_value=(Boom(), "")):
            with self.assertRaises(EngineUnavailable):
                engines.analyze(np.zeros((100, 100, 3), np.uint8))

    def test_confidence_threshold_filters_faces(self):
        sel = EngineSelection.load(); sel.confidence_threshold = 0.95; sel.save()

        class Eng:
            kind = "local"
            def analyze(self, img): return fake_output().faces  # 0.97 mask, 0.91 no mask

        with mock.patch.object(engines, "_build_local", return_value=(Eng(), "")):
            out = engines.analyze(np.zeros((100, 100, 3), np.uint8))
        self.assertEqual(len(out.faces), 1)
