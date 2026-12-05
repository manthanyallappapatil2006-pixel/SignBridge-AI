import argparse
import json
from pathlib import Path

import joblib
import numpy as np

from ml.config import MODEL_DIR, CONFIDENCE_THRESHOLD, WINDOW_SIZE
from ml.preprocess import preprocess_recording
from ml.features import extract_features, feature_names


class SignBridgePredictor:

    def __init__(self, model_path=None, metadata_path=None):
        model_path = Path(model_path or MODEL_DIR / "random_forest.joblib")
        metadata_path = Path(
            metadata_path or MODEL_DIR / "model_metadata.json"
        )

        if not model_path.exists():
            raise FileNotFoundError(f"Model not found: {model_path}")

        if not metadata_path.exists():
            raise FileNotFoundError(
                f"Model metadata not found: {metadata_path}"
            )

        self.model = joblib.load(model_path)

        with open(metadata_path, "r", encoding="utf-8") as file:
            self.metadata = json.load(file)

        expected_features = feature_names()

        if self.metadata.get("feature_names") != expected_features:
            raise ValueError("Model feature configuration does not match.")

        if getattr(self.model, "n_features_in_", None) != len(expected_features):
            raise ValueError("Model feature count does not match the pipeline.")

        if not hasattr(self.model, "predict_proba"):
            raise ValueError("Model does not support probability predictions.")

        self.threshold = float(
            self.metadata.get("confidence_threshold", CONFIDENCE_THRESHOLD)
        )

        if not 0.0 <= self.threshold <= 1.0:
            raise ValueError("Invalid confidence threshold in metadata.")

        self.classes = [str(label) for label in self.model.classes_]

        if not self.classes:
            raise ValueError("Model has no trained classes.")

    def predict_window(self, raw_packets, calibration):
        """
        Predict gesture from one complete raw sensor window.
        """

        if len(raw_packets) != WINDOW_SIZE:
            raise ValueError(
                f"Expected {WINDOW_SIZE} samples, received {len(raw_packets)}"
            )

        processed = preprocess_recording(raw_packets, calibration)

        if processed.shape != (WINDOW_SIZE, 11):
            raise ValueError(
                f"Unexpected processed data shape: {processed.shape}"
            )

        features = extract_features(processed)

        if len(features) != len(feature_names()):
            raise ValueError("Extracted feature count does not match model.")

        if not np.all(np.isfinite(features)):
            raise ValueError("Extracted features contain invalid values.")

        probabilities = self.model.predict_proba(
            features.reshape(1, -1)
        )[0]

        best_index = int(np.argmax(probabilities))

        predicted_label = self.classes[best_index]
        confidence = float(probabilities[best_index])

        accepted = (
            confidence >= self.threshold
            and predicted_label.lower() != "other"
        )

        return {
            "gesture": predicted_label if accepted else "other",
            "confidence": round(confidence, 4),
            "accepted": accepted
        }


def main():
    parser = argparse.ArgumentParser(
        description="SignBridge gesture prediction"
    )

    parser.add_argument("--input", required=True)
    parser.add_argument("--calibration", required=True)

    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as file:
        packets = [
            json.loads(line)
            for line in file
            if line.strip()
        ]

    with open(args.calibration, "r", encoding="utf-8") as file:
        calibration = json.load(file)

    predictor = SignBridgePredictor()

    result = predictor.predict_window(packets, calibration)

    print(json.dumps(result, indent=4))


if __name__ == "__main__":
    main()
