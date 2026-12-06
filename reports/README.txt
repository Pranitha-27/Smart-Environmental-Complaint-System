REPORTS
=======
* text_confusion_matrix.png / text_f1_per_class.png - measured metrics of the
  text model (TF-IDF + Logistic Regression) on a held-out test split.
* metrics.txt - the full console summary of evaluate.py (both models).
* image_confusion_matrix.png - measured metrics of the shipped image model.

IMPORTANT - how the image model was trained (read before quoting accuracy):
  The shipped MobileNetV2 (models/image_model.keras) was trained on 720
  PROCEDURALLY GENERATED scene images (120 per class, distinct visual
  signatures per complaint type - see scripts/generate_image_data.py).
  This proves the full pipeline (generate -> train -> save -> load ->
  predict -> evaluate) and works well for demonstrations, but the numbers
  are NOT real-world field accuracy. For production-grade results:
      1. put real, labelled photos in data/images/<Complaint Type>/
         (see scripts/download_data.md for free datasets),
      2. python train_image_model.py && python evaluate.py
  The rest of the system (text classification, priority, routing,
  escalation) is unaffected by this.
