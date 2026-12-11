import os
import tempfile
import unittest

import cv2
import numpy as np

from apps.core.contracts import LabeledSample, MaskLabel
from apps.modelops import dataset
from apps.modelops.augment import AugmentConfig, augment_image, batches
from apps.modelops.evaluation import classifier_predictor, evaluate_samples, pipeline_predictor
from apps.modelops.metrics import compute_metrics


def _make_dataset(root, n_mask, n_bare, nested=False):
    for name, n in (("with_mask", n_mask), ("without_mask", n_bare)):
        d = os.path.join(root, "Train", name) if nested else os.path.join(root, name)
        os.makedirs(d)
        for i in range(n):
            img = np.full((40, 50, 3), 40 if name == "with_mask" else 200, np.uint8)
            cv2.imwrite(os.path.join(d, f"{i}.jpg"), img)


class DatasetTests(unittest.TestCase):
    def test_split_reproduces_document_table_3_1(self):
        samples = [LabeledSample(f"m{i}", MaskLabel.WITH_MASK) for i in range(1915)] + [
            LabeledSample(f"n{i}", MaskLabel.WITHOUT_MASK) for i in range(1918)
        ]
        split = dataset.split_65_15_20(samples)
        self.assertEqual((len(split.train), len(split.val), len(split.test)), (2492, 574, 767))
        counts = split.counts()
        self.assertAlmostEqual(counts["test"]["with_mask"], 383, delta=1)   # doc: 383 / 384
        self.assertAlmostEqual(counts["train"]["without_mask"], 1247, delta=1)
        paths = {s.path for s in split.train} | {s.path for s in split.val} | {s.path for s in split.test}
        self.assertEqual(len(paths), 3833)  # no leakage / duplicates

    def test_discover_flat_and_nested_layouts(self):
        for nested in (False, True):
            with tempfile.TemporaryDirectory() as root:
                _make_dataset(root, 3, 2, nested)
                found = dataset.discover(root)
                self.assertEqual(sum(s.label is MaskLabel.WITH_MASK for s in found), 3)
                self.assertEqual(sum(s.label is MaskLabel.WITHOUT_MASK for s in found), 2)

    def test_discover_requires_both_classes(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "with_mask"))
            with self.assertRaises(ValueError):
                dataset.discover(root)


class AugmentTests(unittest.TestCase):
    def test_augmentation_keeps_shape_and_dtype(self):
        rng = np.random.default_rng(1)
        img = np.random.default_rng(2).integers(0, 255, (224, 224, 3), dtype=np.uint8)
        for _ in range(20):
            out = augment_image(img, rng, AugmentConfig())
            self.assertEqual(out.shape, img.shape)
            self.assertEqual(out.dtype, np.uint8)

    def test_batches_shapes_scaling_and_one_hot(self):
        with tempfile.TemporaryDirectory() as root:
            _make_dataset(root, 5, 4)
            samples = dataset.discover(root)
            out = list(batches(samples, 4, 224, augment=AugmentConfig(), shuffle=True, seed=3))
            self.assertEqual([len(x) for x, _ in out], [4, 4, 1])
            x, y = out[0]
            self.assertEqual(x.shape, (4, 224, 224, 3))
            self.assertTrue(x.min() >= -1.0 and x.max() <= 1.0)
            self.assertTrue(np.all(y.sum(axis=1) == 1))
            # determinism for a fixed seed/epoch, difference across epochs
            a = next(batches(samples, 4, 224, augment=AugmentConfig(), shuffle=True, seed=3, epoch=0))[0]
            b = next(batches(samples, 4, 224, augment=AugmentConfig(), shuffle=True, seed=3, epoch=0))[0]
            c = next(batches(samples, 4, 224, augment=AugmentConfig(), shuffle=True, seed=3, epoch=1))[0]
            self.assertTrue(np.array_equal(a, b))
            self.assertFalse(np.array_equal(a, c))


class EvaluationTests(unittest.TestCase):
    def test_metrics_values(self):
        m = compute_metrics([0, 0, 1, 1, 1, 0], [0, 1, 1, 1, 0, 0])
        self.assertAlmostEqual(m["accuracy"], 4 / 6)
        self.assertEqual(m["confusion"], [[2, 1], [1, 2]])
        self.assertEqual(m["per_class"]["with_mask"]["support"], 3)

    def test_classifier_mode_scores_dark_as_mask(self):
        class Brightness:
            def predict(self, batch):  # dark -> mask neuron high
                bright = (batch.mean(axis=(1, 2, 3)) + 1) / 2
                return np.stack([1 - bright, bright], axis=1)

        with tempfile.TemporaryDirectory() as root:
            _make_dataset(root, 6, 6)
            result = evaluate_samples(dataset.discover(root), classifier_predictor(Brightness()))
            self.assertEqual(result.samples, 12)
            self.assertEqual(result.unprocessed, 0)
            self.assertAlmostEqual(result.metrics["accuracy"], 1.0)
            self.assertGreater(result.fps, 0)

    def test_pipeline_mode_counts_missed_faces_separately(self):
        class Engine:
            def analyze(self, img):
                return []  # never finds a face

        with tempfile.TemporaryDirectory() as root:
            _make_dataset(root, 2, 2)
            samples = dataset.discover(root)
            with self.assertRaises(ValueError):  # nothing scored -> explicit error, not a fake 0%
                evaluate_samples(samples, pipeline_predictor(Engine()))


if __name__ == "__main__":
    unittest.main()
