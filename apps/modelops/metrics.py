"""Accuracy, precision, recall, F1 (document 3.1) plus the confusion matrix."""
from __future__ import annotations

from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

from apps.core.contracts import MaskLabel
from apps.engines.classifiers import CLASS_ORDER


def compute_metrics(y_true: list[int], y_pred: list[int]) -> dict:
    """y_* are indices into CLASS_ORDER (0 = with mask, 1 = without mask)."""
    if not y_true:
        raise ValueError("No evaluated samples.")
    labels = list(range(len(CLASS_ORDER)))
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, labels=labels, average="weighted", zero_division=0)
    pp, rr, ff, support = precision_recall_fscore_support(y_true, y_pred, labels=labels, average=None, zero_division=0)
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(p), "recall": float(r), "f1": float(f),
        "confusion": confusion_matrix(y_true, y_pred, labels=labels).tolist(),  # rows = truth, cols = prediction
        "per_class": {
            CLASS_ORDER[i].value: {"precision": float(pp[i]), "recall": float(rr[i]), "f1": float(ff[i]), "support": int(support[i])}
            for i in labels
        },
    }


def label_index(label: MaskLabel) -> int:
    return CLASS_ORDER.index(label)
