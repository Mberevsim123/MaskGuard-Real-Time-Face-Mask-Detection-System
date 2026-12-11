"""MobileNetV2 transfer-learning pipeline exactly as described in document section 3.2.3.

Architecture: MobileNetV2 (ImageNet, top removed, last 20 layers unfrozen) ->
GlobalAveragePooling -> Dense 512/256/128/64 (ReLU) each followed by BatchNorm + Dropout(0.5)
-> Dense(2, sigmoid). TensorFlow is imported lazily so the web app runs without it.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field

from .augment import AugmentConfig, batches
from .dataset import Split


@dataclass
class TrainConfig:
    epochs: int = 20
    batch_size: int = 32
    learning_rate: float = 1e-4
    unfreeze_last: int = 20
    input_size: int = 224
    dropout: float = 0.5
    seed: int = 42
    patience: int = 5
    augment: AugmentConfig = field(default_factory=AugmentConfig)


def build_model(cfg: TrainConfig):
    import tensorflow as tf
    from tensorflow.keras import layers

    base = tf.keras.applications.MobileNetV2(
        input_shape=(cfg.input_size, cfg.input_size, 3), include_top=False, weights="imagenet"
    )
    base.trainable = True
    for layer in base.layers[: -cfg.unfreeze_last]:
        layer.trainable = False

    inputs = tf.keras.Input(shape=(cfg.input_size, cfg.input_size, 3))
    x = base(inputs, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    for units in (512, 256, 128, 64):
        x = layers.Dense(units, activation="relu")(x)
        x = layers.BatchNormalization()(x)
        x = layers.Dropout(cfg.dropout)(x)
    outputs = layers.Dense(2, activation="sigmoid", name="mask_head")(x)
    return tf.keras.Model(inputs, outputs, name="maskguard_mobilenetv2")


def _dataset(tf, samples, cfg: TrainConfig, training: bool):
    state = {"epoch": 0}

    def gen():
        epoch = state["epoch"]
        state["epoch"] += 1
        yield from batches(
            samples, cfg.batch_size, cfg.input_size, augment=cfg.augment if training else None,
            shuffle=training, seed=cfg.seed, epoch=epoch,
        )

    spec = (tf.TensorSpec((None, cfg.input_size, cfg.input_size, 3), tf.float32), tf.TensorSpec((None, 2), tf.float32))
    return tf.data.Dataset.from_generator(gen, output_signature=spec).prefetch(2)


def train(split: Split, cfg: TrainConfig, model_path: str, log=print) -> dict:
    import tensorflow as tf

    tf.keras.utils.set_random_seed(cfg.seed)
    model = build_model(cfg)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(cfg.learning_rate),
        loss="binary_crossentropy",  # two sigmoid outputs over one-hot labels
        metrics=[tf.keras.metrics.CategoricalAccuracy(name="accuracy")],  # argmax accuracy, not per-neuron
    )
    log(f"Model parameters: {model.count_params():,} | trainable: {sum(int(tf.size(w)) for w in model.trainable_weights):,}")
    callbacks = [
        tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=cfg.patience, restore_best_weights=True),
        tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=2, min_lr=1e-7),
    ]
    history = model.fit(
        _dataset(tf, split.train, cfg, True), validation_data=_dataset(tf, split.val, cfg, False),
        epochs=cfg.epochs, callbacks=callbacks, verbose=2,
    )
    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    if os.path.exists(model_path):
        shutil.copy2(model_path, model_path + ".previous")
    model.save(model_path)
    return {k: [float(v) for v in vals] for k, vals in history.history.items()}
