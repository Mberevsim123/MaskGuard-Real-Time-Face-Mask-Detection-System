from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.engines import services as engines
from apps.engines.classifiers import KerasMaskClassifier
from apps.modelops import dataset, services
from apps.modelops.augment import AugmentConfig
from apps.modelops.evaluation import classifier_predictor, evaluate_samples
from apps.modelops.models import ModelEvaluation, TrainingRun
from apps.modelops.training import TrainConfig, train


class Command(BaseCommand):
    help = (
        "Fine-tune MobileNetV2 on a mask / no-mask image folder (65/15/20 split), save the model "
        "and record training + test-set evaluation in the database."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dataset", required=True, help="Folder containing with_mask/ and without_mask/ image folders.")
        parser.add_argument("--epochs", type=int, default=20)
        parser.add_argument("--batch-size", type=int, default=32)
        parser.add_argument("--learning-rate", type=float, default=1e-4)
        parser.add_argument("--unfreeze", type=int, default=20, help="Number of final MobileNetV2 layers to fine-tune.")
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--rotation", type=float, default=90.0, help="Max augmentation rotation in degrees (document: 90).")
        parser.add_argument("--zoom-min", type=float, default=1.0)
        parser.add_argument("--zoom-max", type=float, default=2.0)
        parser.add_argument("--activate", action="store_true", help="Make the local engine the active engine afterwards.")

    def handle(self, *args, **o):
        try:
            samples = dataset.discover(o["dataset"])
        except ValueError as exc:
            raise CommandError(str(exc))
        split = dataset.split_65_15_20(samples, o["seed"])
        counts = split.counts()
        self.stdout.write(f"Dataset: {len(samples)} images -> train {len(split.train)}, validation {len(split.val)}, test {len(split.test)}")

        cfg = TrainConfig(
            epochs=o["epochs"], batch_size=o["batch_size"], learning_rate=o["learning_rate"], unfreeze_last=o["unfreeze"],
            seed=o["seed"], augment=AugmentConfig(rotation_deg=o["rotation"], zoom_min=o["zoom_min"], zoom_max=o["zoom_max"]),
        )
        model_path = engines.local_model_path()
        run = TrainingRun.objects.create(
            learning_rate=cfg.learning_rate, epochs_requested=cfg.epochs, batch_size=cfg.batch_size,
            unfrozen_layers=cfg.unfreeze_last, input_size=cfg.input_size, seed=cfg.seed,
            train_samples=len(split.train), val_samples=len(split.val), test_samples=len(split.test),
            class_counts=counts, model_path=model_path,
        )
        try:
            history = train(split, cfg, model_path, log=self.stdout.write)
            size_mb = round(Path(model_path).stat().st_size / 1_000_000, 2)
            run.history = history
            run.epochs_completed = len(history.get("loss", []))
            run.model_size_mb = size_mb
            self.stdout.write("Evaluating on the held-out test split...")
            result = evaluate_samples(split.test, classifier_predictor(KerasMaskClassifier(model_path), cfg.input_size), progress=self.stdout.write)
            ev = services.save_evaluation("local", ModelEvaluation.Mode.CLASSIFIER, result, training_run=run, model_size_mb=size_mb, note="Held-out test split")
            services.finish_run(run, ok=True)
        except Exception as exc:
            services.finish_run(run, ok=False, error=f"{exc.__class__.__name__}: {exc}")
            raise CommandError(f"Training failed: {exc}")

        if o["activate"]:
            engines.set_active_engine("local")
        self.stdout.write(self.style.SUCCESS(
            f"Done. accuracy={ev.accuracy:.2%} precision={ev.precision:.2%} recall={ev.recall:.2%} f1={ev.f1:.2%} "
            f"size={size_mb} MB. Model saved to {model_path}"
        ))
        if not ev.meets_accuracy:
            self.stdout.write(self.style.WARNING("Below the 95% target: tune --learning-rate/--epochs/--batch-size/--rotation (objective 5)."))
