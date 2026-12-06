"""
Train the IMAGE model (MobileNetV2 transfer learning).

IMPORTANT: needs TensorFlow installed (uncomment it in requirements.txt)
and images organised as:

    data/images/Waste Dumping/xxx.jpg
    data/images/Water Pollution/xxx.jpg
    data/images/Air Pollution/xxx.jpg
    data/images/Noise Pollution/xxx.jpg
    data/images/Sewage Overflow/xxx.jpg
    data/images/Irrelevant/xxx.jpg

See scripts/download_data.md for free datasets and how to organise them.

Two-stage training:
  Stage 1 - train only the new classification head (base frozen), with
            data augmentation and early stopping.
  Stage 2 - fine-tune the last 40 layers of MobileNetV2 with a tiny
            learning rate.

Run:  python train_image_model.py
Saves models/image_model.keras + models/image_labels.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import Config
from ml.image_model import BATCH_SIZE, SEED, build_datasets, build_model, fine_tune


def main():
    try:
        import tensorflow as tf
    except ImportError:
        sys.exit("TensorFlow is not installed. Uncomment 'tensorflow' in "
                 "requirements.txt and run: pip install tensorflow")

    if not Config.DATA_DIR.joinpath("images").exists():
        sys.exit("data/images/ not found - see scripts/download_data.md")

    print("Loading datasets from data/images ...")
    train_ds, val_ds, class_names = build_datasets(Config.DATA_DIR / "images")
    print(f"Classes ({len(class_names)}): {class_names}")

    model, base = build_model(num_classes=len(class_names))

    # ---- Stage 1: train the head only -----------------------------------
    callbacks = [
        tf.keras.callbacks.EarlyStopping(
            monitor="val_loss", patience=3, restore_best_weights=True),
    ]
    print("\n=== Stage 1: training the classification head ===")
    import os
    head_epochs = int(os.environ.get("HEAD_EPOCHS", "20"))
    model.fit(train_ds, validation_data=val_ds, epochs=head_epochs,
              callbacks=callbacks)

    # ---- Stage 2: fine-tune the top of the base --------------------------
    print("\n=== Stage 2: fine-tuning the last 40 layers ===")
    import os
    ft_epochs = int(os.environ.get("FT_EPOCHS", "10"))
    if ft_epochs > 0:
        fine_tune(model, base, train_ds, val_ds, unfreeze_last=40, epochs=ft_epochs)
    else:
        print("FT_EPOCHS=0 -> skipping fine-tuning (memory-friendly head-only mode)")

    # ---- Evaluate and save ------------------------------------------------
    val_loss, val_acc = model.evaluate(val_ds, verbose=0)
    print(f"\nMeasured validation accuracy: {val_acc:.4f} (loss {val_loss:.4f})")

    Config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model.save(Config.IMAGE_MODEL_PATH)
    Config.IMAGE_LABELS_PATH.write_text(json.dumps(class_names))
    print(f"Saved model -> {Config.IMAGE_MODEL_PATH}")
    print(f"Saved labels -> {Config.IMAGE_LABELS_PATH}")


if __name__ == "__main__":
    main()
