import argparse
import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit

from ml.config import (
    MODEL_DIR,
    RANDOM_STATE,
    TEST_SIZE,
    PROTOCOL_VERSION,
    SAMPLING_RATE_HZ,
    WINDOW_SIZE,
    ACCEL_RANGE_G,
    GYRO_RANGE_DPS,
    ACCEL_SENSITIVITY,
    GYRO_SENSITIVITY,
    GRAVITY,
    CONFIDENCE_THRESHOLD,
)
from ml.features import feature_names
from ml.evaluate import evaluate_model


def validate_dataset(df):
    required_columns = (
        ["participant_id", "trial_id", "recording_id", "label"]
        + feature_names()
    )

    missing = [
        column for column in required_columns
        if column not in df.columns
    ]

    if missing:
        raise ValueError(f"Missing dataset columns: {missing}")

    if df.empty:
        raise ValueError("Dataset is empty.")

    if df[required_columns].isnull().any().any():
        raise ValueError("Dataset contains missing values.")

    for column in ["participant_id", "trial_id", "recording_id", "label"]:
        df[column] = df[column].astype(str).str.strip()

        if (df[column] == "").any():
            raise ValueError(f"Empty values found in {column}.")

    if df["label"].nunique() < 2:
        raise ValueError("At least two gesture classes are required.")

    features = df[feature_names()].apply(
        pd.to_numeric,
        errors="coerce",
    )

    if features.isnull().any().any():
        raise ValueError("Features contain non-numeric or missing values.")

    if not np.isfinite(features.to_numpy(dtype=float)).all():
        raise ValueError("Features contain NaN or infinite values.")

    df[feature_names()] = features

    return df


def create_group_split(X, y, groups):
    """Find a split with every class represented in training."""

    all_classes = set(y.unique())

    splitter = GroupShuffleSplit(
        n_splits=50,
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
    )

    best_split = None
    best_score = None

    for train_indices, test_indices in splitter.split(
        X, y, groups=groups
    ):
        train_classes = set(y.iloc[train_indices].unique())
        test_classes = set(y.iloc[test_indices].unique())

        if train_classes != all_classes:
            continue

        # Prefer maximum test class coverage and a test size
        # close to the configured target.
        score = (
            len(test_classes),
            -abs(len(test_indices) / len(y) - TEST_SIZE),
        )

        if best_score is None or score > best_score:
            best_score = score
            best_split = (train_indices, test_indices)

    if best_split is None:
        raise ValueError(
            "Could not create a group split containing every gesture "
            "class in training. Collect more trials or participants "
            "for the missing classes."
        )

    return best_split


def train_model(dataset_path):
    dataset_path = Path(dataset_path)

    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    df = pd.read_csv(dataset_path)
    df = validate_dataset(df)

    feature_columns = feature_names()

    X = df[feature_columns]
    y = df["label"]

    participants = df["participant_id"].nunique()

    if participants >= 2:
        groups = df["participant_id"]
        split_type = "participant-wise"

    else:
        groups = df["trial_id"]

        if groups.nunique() < 2:
            raise ValueError(
                "At least two separate trials are required "
                "when only one participant is available."
            )

        split_type = "trial-wise"

        warnings.warn(
            "Only one participant found. Results cannot measure "
            "generalization to unseen participants."
        )

    train_indices, test_indices = create_group_split(
        X, y, groups
    )

    X_train = X.iloc[train_indices]
    X_test = X.iloc[test_indices]

    y_train = y.iloc[train_indices]
    y_test = y.iloc[test_indices]

    train_classes = sorted(y_train.unique().tolist())
    test_classes = sorted(y_test.unique().tolist())
    all_classes = sorted(y.unique().tolist())

    missing_test_classes = sorted(
        set(all_classes) - set(test_classes)
    )

    if missing_test_classes:
        warnings.warn(
            "These classes are absent from the test split: "
            f"{missing_test_classes}. Their test performance "
            "cannot be measured."
        )

    model = RandomForestClassifier(
        n_estimators=200,
        max_depth=None,
        min_samples_split=2,
        class_weight="balanced",
        random_state=RANDOM_STATE,
        n_jobs=-1,
    )

    print("\nTraining Random Forest...")
    model.fit(X_train, y_train)

    print(f"\nSplit type: {split_type}")
    print(f"Training samples: {len(X_train)}")
    print(f"Testing samples: {len(X_test)}")
    print(f"Training classes: {train_classes}")
    print(f"Testing classes: {test_classes}")

    results = evaluate_model(
        model,
        X_test,
        y_test,
        labels=all_classes,
    )

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    model_path = MODEL_DIR / "random_forest.joblib"
    metadata_path = MODEL_DIR / "model_metadata.json"

    joblib.dump(model, model_path)

    metadata = {
        "model_type": "RandomForestClassifier",
        "protocol_version": PROTOCOL_VERSION,
        "feature_names": feature_columns,
        "labels": all_classes,
        "training_classes": train_classes,
        "testing_classes": test_classes,
        "missing_test_classes": missing_test_classes,
        "split_type": split_type,
        "random_state": RANDOM_STATE,
        "test_size": TEST_SIZE,
        "dataset_rows": len(df),
        "participant_count": participants,
        "recording_count": int(df["recording_id"].nunique()),
        "window_size": WINDOW_SIZE,
        "sampling_rate_hz": SAMPLING_RATE_HZ,
        "preprocessing": {
            "flex_normalization": "calibrated_0_to_1",
            "accelerometer_range_g": ACCEL_RANGE_G,
            "gyroscope_range_dps": GYRO_RANGE_DPS,
            "accelerometer_sensitivity": ACCEL_SENSITIVITY,
            "gyroscope_sensitivity": GYRO_SENSITIVITY,
            "gravity": GRAVITY,
            "feature_count": len(feature_columns),
        },
        "confidence_threshold": CONFIDENCE_THRESHOLD,
        "library_versions": {
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
        "metrics": {
            "accuracy": results["accuracy"],
            "macro_f1": results["macro_f1"],
        },
    }

    with open(metadata_path, "w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=4)

    print(f"\nModel saved: {model_path}")
    print(f"Metadata saved: {metadata_path}")

    return model, results


def main():
    parser = argparse.ArgumentParser(
        description="Train the SignBridge Random Forest model"
    )

    parser.add_argument(
        "--dataset",
        required=True,
        help="Path to the processed feature CSV",
    )

    args = parser.parse_args()
    train_model(args.dataset)


if __name__ == "__main__":
    main()
