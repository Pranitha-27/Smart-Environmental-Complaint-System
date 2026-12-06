"""
Train the TEXT model (TF-IDF + Logistic Regression).

Run AFTER generating the dataset:
    python scripts/generate_text_data.py
    python train_text_model.py

Saves models/text_model.pkl (vectorizer + classifier + measured metrics) and
prints accuracy / precision / recall / F1 and a confusion matrix. The numbers
printed are REAL measurements on a held-out 20% test split - do not edit them.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import joblib

from config import Config
from ml.text_model import load_dataset, report, train


def main():
    if not Config.TEXT_DATA_PATH.exists():
        sys.exit("Dataset not found. Run: python scripts/generate_text_data.py")

    texts, labels = load_dataset(Config.TEXT_DATA_PATH)
    print(f"Loaded {len(texts)} examples, {len(set(labels))} classes.")

    vectorizer, classifier, metrics, y_test, y_pred = train(texts, labels)

    print("\n=== Measured results on the held-out test set ===")
    for key, value in metrics.items():
        print(f"{key:16s}: {value:.4f}" if isinstance(value, float) else f"{key:16s}: {value}")
    print()
    print(report(y_test, y_pred))

    Config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "vectorizer": vectorizer,
        "classifier": classifier,
        "metrics": metrics,
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    joblib.dump(payload, Config.TEXT_MODEL_PATH)
    print(f"\nSaved model -> {Config.TEXT_MODEL_PATH}")


if __name__ == "__main__":
    main()
