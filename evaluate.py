"""
Evaluate BOTH models and save the metric plots to reports/.

  python evaluate.py

* TEXT model  : retrains the TF-IDF + LogisticRegression pipeline on
                data/text/complaints.csv (deterministic seed) and measures it
                on a held-out 20 % test split.
* IMAGE model : loads models/image_model.keras if it exists (together with
                data/images/) and measures it on a validation split. If the
                image model is not trained yet, that part is skipped with a
                clear note - the app then runs in demo mode.

Reports only REAL measured numbers. Outputs:
  reports/text_confusion_matrix.png
  reports/text_f1_per_class.png
  reports/image_confusion_matrix.png   (only when the image model exists)
  reports/metrics.txt                  (console summary copy)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import matplotlib

matplotlib.use("Agg")                     # no display needed - just save files
import matplotlib.pyplot as plt
import numpy as np

from config import Config
from ml.text_model import load_dataset, train

REPORTS = Path(__file__).resolve().parent / "reports"
REPORTS.mkdir(exist_ok=True)
LINES = []


def out(text=""):
    print(text)
    LINES.append(str(text))


def save_confusion_matrix(cm, labels, title, path):
    fig, ax = plt.subplots(figsize=(7.5, 6.5))
    im = ax.imshow(cm, cmap="Greens")
    ax.set_xticks(range(len(labels)), labels, rotation=35, ha="right",
                  fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() / 2 else "black",
                    fontsize=9)
    ax.set_title(title)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    fig.colorbar(im, shrink=0.8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1. TEXT model
# ---------------------------------------------------------------------------
out("=" * 62)
out("TEXT MODEL  (TF-IDF + Logistic Regression)")
out("=" * 62)

texts, labels = load_dataset(Config.TEXT_DATA_PATH)
vectorizer, classifier, metrics, y_test, y_pred = train(texts, labels)

out(f"dataset          : {len(texts)} examples, {len(set(labels))} classes")
out(f"train/test split : {metrics['n_train']} / {metrics['n_test']}"
    "  (stratified 80/20)")
out(f"accuracy         : {metrics['accuracy']:.4f}")
out(f"precision (macro): {metrics['precision_macro']:.4f}")
out(f"recall    (macro): {metrics['recall_macro']:.4f}")
out(f"F1        (macro): {metrics['f1_macro']:.4f}")

from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

names = sorted(set(y_test))
cm = confusion_matrix(y_test, y_pred, labels=names)
out("")
out("Confusion matrix (rows = true, columns = predicted):")
header = " ".join(f"{n[:12]:>14s}" for n in names)
out(" " * 16 + header)
for name, row in zip(names, cm):
    out(f"{name[:16]:>16s} " + " ".join(f"{v:>14d}" for v in row))

save_confusion_matrix(cm, names,
                      "Text model - confusion matrix (test split)",
                      REPORTS / "text_confusion_matrix.png")

prec, rec, f1, _ = precision_recall_fscore_support(y_test, y_pred,
                                                   labels=names,
                                                   zero_division=0)
fig, ax = plt.subplots(figsize=(7.5, 4))
x = np.arange(len(names))
ax.bar(x - 0.2, prec, 0.4, label="precision", color="#3a7bd6")
ax.bar(x + 0.2, f1, 0.4, label="F1", color="#1b7f4d")
ax.set_xticks(x, names, rotation=20, ha="right", fontsize=8)
ax.set_ylim(0, 1.05)
ax.set_title("Text model - precision and F1 per class (test split)")
ax.legend()
fig.tight_layout()
fig.savefig(REPORTS / "text_f1_per_class.png", dpi=130)
plt.close(fig)
out("")
out("saved: reports/text_confusion_matrix.png, reports/text_f1_per_class.png")

# ---------------------------------------------------------------------------
# 2. IMAGE model (only when trained)
# ---------------------------------------------------------------------------
out("")
out("=" * 62)
out("IMAGE MODEL  (MobileNetV2 transfer learning)")
out("=" * 62)

if Config.IMAGE_MODEL_PATH.exists():
    import tensorflow as tf
    from ml.image_model import BATCH_SIZE, IMG_SIZE, build_datasets

    train_ds, val_ds, class_names = build_datasets(Config.DATA_DIR / "images")
    model = tf.keras.models.load_model(Config.IMAGE_MODEL_PATH)

    y_true, y_pred = [], []
    for batch_x, batch_y in val_ds:
        preds = model.predict(batch_x, verbose=0)
        y_pred.extend(int(np.argmax(p)) for p in preds)
        y_true.extend(int(b) for b in batch_y.numpy())

    acc = float(np.mean(np.array(y_true) == np.array(y_pred)))
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0)
    out(f"classes          : {class_names}")
    out(f"val examples     : {len(y_true)}")
    out(f"accuracy         : {acc:.4f}")
    out(f"precision (macro): {prec:.4f}")
    out(f"recall    (macro): {rec:.4f}")
    out(f"F1        (macro): {f1:.4f}")

    cm = confusion_matrix(y_true, y_pred)
    save_confusion_matrix(cm, class_names,
                          "Image model - confusion matrix (validation split)",
                          REPORTS / "image_confusion_matrix.png")
    out("saved: reports/image_confusion_matrix.png")
else:
    out("NOT TRAINED YET - skipped (the app runs in demo mode for images).")
    out("To train it: install TensorFlow, add images to data/images/<class>/")
    out("(see scripts/download_data.md), then: python train_image_model.py")

# ---------------------------------------------------------------------------
# save the summary
# ---------------------------------------------------------------------------
(REPORTS / "metrics.txt").write_text("\n".join(LINES) + "\n", encoding="utf-8")
print("\nfull summary saved -> reports/metrics.txt")
