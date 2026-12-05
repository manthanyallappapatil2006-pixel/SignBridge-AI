
import numpy as np

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)


def evaluate_model(model, X_test, y_test, labels=None):
    """
    Evaluate a trained classification model.

    X_test: Test feature matrix
    y_test: Actual labels
    """

    X_test = np.asarray(X_test)
    y_test = np.asarray(y_test)

    if len(X_test) == 0:
        raise ValueError("Test dataset is empty.")

    if len(X_test) != len(y_test):
        raise ValueError("X_test and y_test sizes do not match.")

    predictions = model.predict(X_test)

    accuracy = accuracy_score(y_test, predictions)
    macro_f1 = f1_score(
        y_test,
        predictions,
        average="macro",
        zero_division=0,
    )

    report = classification_report(
        y_test,
        predictions,
        labels=labels,
        zero_division=0,
    )

    matrix = confusion_matrix(
        y_test,
        predictions,
        labels=labels,
    )

    results = {
        "accuracy": float(accuracy),
        "macro_f1": float(macro_f1),
        "classification_report": report,
        "confusion_matrix": matrix.tolist(),
    }

    print("\n===== MODEL EVALUATION =====")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Macro F1: {macro_f1:.4f}")

    print("\nClassification Report:")
    print(report)

    print("Confusion Matrix:")
    print(matrix)

    return results
