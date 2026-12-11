"""Framework-free tests: run with `python -m unittest discover -s tests/unit -t .`"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import cv2
import numpy as np

from apps.core.contracts import BoundingBox, EngineResponseError, EngineUnavailable, FaceResult, MaskLabel
from apps.engines.classifiers import CLASS_ORDER, preprocess_bgr, preprocess_faces
from apps.engines.external_engine import ExternalAPIEngine, ExternalSettings, parse_predictions
from apps.engines.face_detectors import HaarFaceDetector, build_face_detector
from apps.engines.local_engine import LocalMobileNetV2Engine

ROBOFLOW_PAYLOAD = {
    "time": 0.05,
    "image": {"width": 640, "height": 480},
    "predictions": [
        {"x": 200, "y": 150, "width": 100, "height": 120, "confidence": 0.97, "class": "mask"},
        {"x": 420, "y": 200, "width": 80, "height": 100, "confidence": 0.91, "class": "No Mask"},
        {"x": 50, "y": 50, "width": 40, "height": 40, "confidence": 0.30, "class": "mask"},
        {"x": 300, "y": 300, "width": 60, "height": 60, "confidence": 0.88, "class": "person"},
    ],
}


class ParsingTests(unittest.TestCase):
    def test_roboflow_mapping_matches_contract(self):
        s = ExternalSettings(endpoint_url="http://x", api_key="k", min_confidence=0.5)
        faces = parse_predictions(ROBOFLOW_PAYLOAD, s, 640, 480)
        self.assertEqual(len(faces), 2)  # low-confidence and non-mask class dropped
        masked, bare = faces
        self.assertIs(masked.label, MaskLabel.WITH_MASK)
        self.assertIs(bare.label, MaskLabel.WITHOUT_MASK)
        # centre (200,150) size 100x120 -> top-left (150, 90)
        self.assertEqual(masked.box, BoundingBox(150, 90, 100, 120))
        self.assertAlmostEqual(masked.confidence, 0.97)

    def test_generic_nested_xyxy_normalised_percent(self):
        payload = {"result": {"faces": [{"tag": "WithoutMask", "score": 93.0, "bbox": [0.1, 0.2, 0.3, 0.6]}]}}
        s = ExternalSettings(
            endpoint_url="http://x", api_key="k", predictions_path="result.faces", label_key="tag",
            confidence_key="score", bbox_format="xyxy", bbox_container="bbox", bbox_normalized=True,
        )
        (face,) = parse_predictions(payload, s, 1000, 500)
        self.assertIs(face.label, MaskLabel.WITHOUT_MASK)
        self.assertAlmostEqual(face.confidence, 0.93)
        self.assertEqual(face.box, BoundingBox(100, 100, 200, 200))

    def test_missing_predictions_path_is_reported(self):
        s = ExternalSettings(endpoint_url="http://x", api_key="k")
        with self.assertRaises(EngineResponseError):
            parse_predictions({"oops": []}, s, 10, 10)

    def test_empty_prediction_list_is_valid(self):
        s = ExternalSettings(endpoint_url="http://x", api_key="k")
        self.assertEqual(parse_predictions({"predictions": []}, s, 10, 10), [])


class _Handler(BaseHTTPRequestHandler):
    seen = {}

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        _Handler.seen = {"path": self.path, "ctype": self.headers.get("Content-Type"), "len": len(body)}
        if "api_key=good" not in self.path:
            self.send_response(403)
            self.end_headers()
            return
        data = json.dumps(ROBOFLOW_PAYLOAD).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # silence
        pass


class ExternalEngineHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _engine(self, key):
        return ExternalAPIEngine(ExternalSettings(endpoint_url=f"http://127.0.0.1:{self.port}/mask/1", api_key=key, timeout=3))

    def test_round_trip_returns_same_contract_as_local_engine(self):
        faces = self._engine("good").analyze(np.zeros((480, 640, 3), np.uint8))
        self.assertTrue(all(isinstance(f, FaceResult) for f in faces))
        self.assertEqual([f.label for f in faces], [MaskLabel.WITH_MASK, MaskLabel.WITHOUT_MASK, MaskLabel.WITH_MASK])
        self.assertIn("api_key=good", _Handler.seen["path"])
        self.assertEqual(_Handler.seen["ctype"], "application/x-www-form-urlencoded")
        self.assertGreater(_Handler.seen["len"], 100)

    def test_bad_credentials_become_engine_unavailable(self):
        with self.assertRaises(EngineUnavailable):
            self._engine("bad").analyze(np.zeros((48, 64, 3), np.uint8))

    def test_unreachable_host(self):
        engine = ExternalAPIEngine(ExternalSettings(endpoint_url="http://127.0.0.1:9/x", api_key="k", timeout=1))
        with self.assertRaises(EngineUnavailable):
            engine.analyze(np.zeros((48, 64, 3), np.uint8))

    def test_missing_key_is_rejected_up_front(self):
        with self.assertRaises(EngineUnavailable):
            ExternalAPIEngine(ExternalSettings(endpoint_url="http://x", api_key=""))

    def test_bearer_auth_keeps_key_out_of_query_parameters(self):
        engine = ExternalAPIEngine(
            ExternalSettings(endpoint_url="https://serverless.roboflow.com/model/1", api_key="test-key", auth_mode="bearer")
        )

        request = engine._build_request(b"image")

        self.assertEqual(request["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(request["params"], {})
        self.assertEqual(request["data"], "aW1hZ2U=")


class _FakeDetector:
    name = "fake"

    def detect(self, image):
        return [BoundingBox(10, 10, 60, 60), BoundingBox(100, 20, 50, 50), BoundingBox(5, 5, 8, 8)]


class _FakeClassifier:
    def predict(self, batch):
        assert batch.shape[1:] == (224, 224, 3)
        assert batch.min() >= -1.0 and batch.max() <= 1.0
        # first face: mask, second: no mask (sigmoid-style scores)
        return np.array([[0.9, 0.1], [0.2, 0.8]], dtype=np.float32)[: len(batch)]


class LocalPipelineTests(unittest.TestCase):
    def test_pipeline_filters_tiny_faces_and_maps_class_order(self):
        engine = LocalMobileNetV2Engine(_FakeDetector(), _FakeClassifier(), min_face_px=20)
        faces = engine.analyze(np.full((200, 300, 3), 128, np.uint8))
        self.assertEqual(len(faces), 2)
        self.assertIs(faces[0].label, CLASS_ORDER[0])
        self.assertIs(faces[1].label, MaskLabel.WITHOUT_MASK)
        self.assertAlmostEqual(faces[1].confidence, 0.8, places=5)

    def test_preprocess_matches_mobilenet_v2_scaling(self):
        img = np.zeros((10, 10, 3), np.uint8)
        img[..., 2] = 255  # pure red in BGR
        out = preprocess_bgr(img, 224)
        self.assertEqual(out.shape, (224, 224, 3))
        self.assertAlmostEqual(float(out[0, 0, 0]), 1.0)   # R channel -> +1
        self.assertAlmostEqual(float(out[0, 0, 1]), -1.0)  # G -> -1

    def test_empty_batch_shape(self):
        self.assertEqual(preprocess_faces(np.zeros((50, 50, 3), np.uint8), []).shape, (0, 224, 224, 3))

    @unittest.skipUnless(hasattr(cv2, "CascadeClassifier"), "needs OpenCV 4.x")
    def test_haar_detector_builds_and_runs(self):
        det = HaarFaceDetector()
        self.assertEqual(det.detect(np.zeros((240, 320, 3), np.uint8)), [])

    def test_mtcnn_preference_falls_back_with_note(self):
        try:
            detector, note = build_face_detector("mtcnn")
        except EngineUnavailable as exc:  # neither MTCNN nor OpenCV 4 cascades present
            self.assertIn("CascadeClassifier", str(exc))
            return
        self.assertIn(detector.name, {"mtcnn", "opencv-haar"})
        if detector.name == "opencv-haar":
            self.assertIn("MTCNN unavailable", note)


if __name__ == "__main__":
    unittest.main()
