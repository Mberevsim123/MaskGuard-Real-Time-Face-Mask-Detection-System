from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.contracts import EngineError
from apps.engines import services as engines
from apps.modelops import dataset, services
from apps.modelops.evaluation import classifier_predictor, evaluate_samples, pipeline_predictor
from apps.modelops.models import ModelEvaluation


class Command(BaseCommand):
    help = "Score the local model or the external API on the same held-out test split, so the two engines can be compared."

    def add_arguments(self, parser):
        parser.add_argument("--engine", choices=["local", "external"], required=True)
        parser.add_argument("--dataset", required=True)
        parser.add_argument("--mode", choices=["classifier", "pipeline"], default=None,
                            help="classifier = MobileNetV2 on face crops (local only). pipeline = detect + classify (default for external).")
        parser.add_argument("--limit", type=int, default=None, help="Max images (external defaults to 100 to protect API quota).")
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args, **o):
        kind = o["engine"]
        mode = o["mode"] or ("classifier" if kind == "local" else "pipeline")
        if kind == "external" and mode == "classifier":
            raise CommandError("The external API only supports --mode pipeline.")
        limit = o["limit"] or (100 if kind == "external" else None)
        try:
            split = dataset.split_65_15_20(dataset.discover(o["dataset"]), o["seed"])
            engine, note = engines.build_engine(kind)
        except (ValueError, EngineError) as exc:
            raise CommandError(str(exc))
        if note:
            self.stdout.write(self.style.WARNING(note))

        predictor = classifier_predictor(engine.classifier, engine.input_size) if mode == "classifier" else pipeline_predictor(engine)
        self.stdout.write(f"Evaluating {kind} engine ({mode}) on {limit or len(split.test)} of {len(split.test)} test images...")
        try:
            result = evaluate_samples(split.test, predictor, limit=limit, progress=self.stdout.write)
        except (ValueError, EngineError) as exc:
            raise CommandError(f"Evaluation failed: {exc}")

        size = None
        if kind == "local":
            path = Path(engines.local_model_path())
            size = round(path.stat().st_size / 1_000_000, 2) if path.exists() else None
        ev = services.save_evaluation(kind, mode, result, model_size_mb=size, note=f"Test split, {result.samples} scored")
        self.stdout.write(self.style.SUCCESS(
            f"accuracy={ev.accuracy:.2%} precision={ev.precision:.2%} recall={ev.recall:.2%} f1={ev.f1:.2%} "
            f"| {ev.fps:.1f} img/s | no-face/unreadable: {ev.unprocessed}"
        ))
