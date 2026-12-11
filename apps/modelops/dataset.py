"""Dataset discovery and the 65/15/20 split from document Table 3.1 (framework-free)."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass

from sklearn.model_selection import train_test_split

from apps.core.contracts import LabeledSample, MaskLabel

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

_ALIASES = {
    "with_mask": MaskLabel.WITH_MASK, "withmask": MaskLabel.WITH_MASK, "mask": MaskLabel.WITH_MASK,
    "masked": MaskLabel.WITH_MASK, "mask_on": MaskLabel.WITH_MASK,
    "without_mask": MaskLabel.WITHOUT_MASK, "withoutmask": MaskLabel.WITHOUT_MASK, "no_mask": MaskLabel.WITHOUT_MASK,
    "nomask": MaskLabel.WITHOUT_MASK, "unmasked": MaskLabel.WITHOUT_MASK, "mask_off": MaskLabel.WITHOUT_MASK,
}


def _norm(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


@dataclass
class Split:
    train: list[LabeledSample]
    val: list[LabeledSample]
    test: list[LabeledSample]

    def counts(self) -> dict:
        def by_class(items):
            return {lbl.value: sum(1 for s in items if s.label is lbl) for lbl in MaskLabel}

        return {"train": by_class(self.train), "val": by_class(self.val), "test": by_class(self.test)}


def discover(root: str) -> list[LabeledSample]:
    """Collect images from every folder named like with_mask / without_mask under root."""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise ValueError(f"Dataset folder not found: {root}")
    samples: list[LabeledSample] = []
    for dirpath, _dirs, files in os.walk(root):
        label = None
        probe = dirpath
        while True:  # nearest ancestor (inside root) whose name identifies a class
            label = _ALIASES.get(_norm(os.path.basename(probe)))
            if label or probe == root:
                break
            probe = os.path.dirname(probe)
        if label is None:
            continue
        for name in sorted(files):
            if os.path.splitext(name)[1].lower() in IMAGE_EXTS:
                samples.append(LabeledSample(path=os.path.join(dirpath, name), label=label))
    present = {s.label for s in samples}
    if present != set(MaskLabel):
        raise ValueError("Dataset must contain both a 'with_mask' and a 'without_mask' folder with images.")
    return samples


def split_65_15_20(samples: list[LabeledSample], seed: int = 42) -> Split:
    """Stratified split; for 3,833 images this yields 2,492 / 574 / 767 exactly as in Table 3.1."""
    n = len(samples)
    n_test = math.ceil(0.20 * n)
    n_val = int(0.15 * n)
    labels = [s.label.value for s in samples]
    rest, test = train_test_split(samples, test_size=n_test, stratify=labels, random_state=seed)
    train, val = train_test_split(rest, test_size=n_val, stratify=[s.label.value for s in rest], random_state=seed)
    return Split(train=train, val=val, test=test)
