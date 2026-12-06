"""
Text classifier: TF-IDF features + Logistic Regression.

Why this model?
  * tiny, fast, fully explainable - perfect for a student project
  * TF-IDF turns each description into word/phrase importance scores
  * LogisticRegression then picks the most likely complaint type and gives
    us a confidence via predict_proba().
"""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score, classification_report, confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split


def load_dataset(csv_path):
    """Read data/text/complaints.csv with columns description,type."""
    import csv
    texts, labels = [], []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            texts.append(row["description"].strip())
            labels.append(row["type"].strip())
    return texts, labels


def train(texts, labels, random_state=42):
    """
    Train and evaluate. Returns (vectorizer, classifier, metrics_dict,
    y_test, y_pred) so the caller can print a confusion matrix.
    """
    # 80/20 split, stratified so every class appears proportionally.
    x_train, x_test, y_train, y_test = train_test_split(
        texts, labels, test_size=0.20, stratify=labels, random_state=random_state)

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),      # single words + 2-word phrases
        max_features=5000,
        sublinear_tf=True,
    )
    x_train_v = vectorizer.fit_transform(x_train)

    classifier = LogisticRegression(max_iter=2000, class_weight="balanced")
    classifier.fit(x_train_v, y_train)

    y_pred = classifier.predict(vectorizer.transform(x_test))
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_test, y_pred, average="macro", zero_division=0)
    metrics = {
        "accuracy": accuracy_score(y_test, y_pred),
        "precision_macro": precision,
        "recall_macro": recall,
        "f1_macro": f1,
        "n_train": len(x_train),
        "n_test": len(x_test),
    }
    return vectorizer, classifier, metrics, y_test, y_pred


def report(y_test, y_pred):
    """Human-readable metrics + confusion matrix (for the console)."""
    lines = []
    lines.append(classification_report(y_test, y_pred, zero_division=0))
    labels = sorted(set(y_test) | set(y_pred))
    cm = confusion_matrix(y_test, y_pred, labels=labels)
    lines.append("Confusion matrix (rows = true, cols = predicted):")
    header = " ".join(f"{l[:14]:>16s}" for l in labels)
    lines.append(" " * 18 + header)
    for label, row in zip(labels, cm):
        lines.append(f"{label[:16]:>18s} " + " ".join(f"{v:>16d}" for v in row))
    return "\n".join(lines)
