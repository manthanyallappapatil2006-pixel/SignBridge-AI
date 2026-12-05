import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.config import (
    RAW_DATA_DIR,
    PROCESSED_DATA_DIR,
    WINDOW_SIZE,
    SAMPLING_RATE_HZ,
)
from ml.preprocess import preprocess_recording
from ml.features import extract_features, feature_names


def load_metadata(metadata_path):
    with open(metadata_path, "r", encoding="utf-8") as file:
        metadata = json.load(file)

    required = [
        "recording_id",
        "participant_id",
        "trial_id",
        "gesture_label",
        "calibration",
    ]

    for key in required:
        if key not in metadata or metadata[key] in (None, ""):
            raise ValueError(f"Missing metadata field: {key}")

    return metadata


def load_packets(recording_path):
    packets = []

    with open(recording_path, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                packet = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {error}"
                )

            if not isinstance(packet, dict):
                raise ValueError(
                    f"Packet at line {line_number} must be a JSON object."
                )

            for key, expected_length in [
                ("flex_adc", 5),
                ("mpu6050_raw", 6),
            ]:
                values = packet.get(key)

                if not isinstance(values, list) or len(values) != expected_length:
                    raise ValueError(
                        f"Invalid {key} at line {line_number}."
                    )

                try:
                    numeric_values = np.asarray(values, dtype=float)
                except (TypeError, ValueError):
                    raise ValueError(
                        f"Non-numeric {key} at line {line_number}."
                    )

                if not np.isfinite(numeric_values).all():
                    raise ValueError(
                        f"Non-finite {key} at line {line_number}."
                    )

            for key in ["timestamp_ms", "sequence"]:
                value = packet.get(key)

                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < 0
                ):
                    raise ValueError(
                        f"Invalid {key} at line {line_number}."
                    )

            packets.append(packet)

    if not packets:
        raise ValueError("Recording contains no packets.")

    return packets


def validate_window_timing(packets):
    """Reject windows with sequence gaps or unusually large time gaps."""

    for previous, current in zip(packets, packets[1:]):
        sequence_difference = (
            current["sequence"] - previous["sequence"]
        )

        timestamp_difference = (
            current["timestamp_ms"] - previous["timestamp_ms"]
        )

        if sequence_difference != 1:
            return False

        if timestamp_difference <= 0:
            return False

        # Allow normal timing jitter, but reject gaps over 2 sample intervals.
        expected_interval = 1000 / SAMPLING_RATE_HZ

        if timestamp_difference > expected_interval * 2:
            return False

    return True


def process_recording(recording_path):
    metadata_path = recording_path.with_name(
        recording_path.stem + ".metadata.json"
    )

    if not metadata_path.exists():
        raise FileNotFoundError(
            f"Metadata file not found: {metadata_path.name}"
        )

    metadata = load_metadata(metadata_path)
    packets = load_packets(recording_path)

    calibration = metadata["calibration"]

    rows = []
    rejected_windows = 0

    # Non-overlapping windows; never combine separate recordings.
    for start in range(0, len(packets) - WINDOW_SIZE + 1, WINDOW_SIZE):
        window_packets = packets[start:start + WINDOW_SIZE]

        if not validate_window_timing(window_packets):
            rejected_windows += 1
            continue

        processed_window = preprocess_recording(
            window_packets,
            calibration,
        )

        if processed_window.shape != (WINDOW_SIZE, 11):
            raise ValueError(
                f"Unexpected processed window shape: "
                f"{processed_window.shape}"
            )

        features = extract_features(
            processed_window,
            sampling_rate=SAMPLING_RATE_HZ,
        )

        row = {
            "participant_id": metadata["participant_id"],
            "trial_id": metadata["trial_id"],
            "recording_id": metadata["recording_id"],
            "label": metadata["gesture_label"],
        }

        row.update(
            dict(zip(feature_names(), features.tolist()))
        )

        rows.append(row)

    incomplete_samples = len(packets) % WINDOW_SIZE

    return rows, {
        "recording": recording_path.name,
        "packets": len(packets),
        "accepted_windows": len(rows),
        "rejected_windows": rejected_windows,
        "incomplete_tail_samples": incomplete_samples,
    }


def build_dataset(input_dir=RAW_DATA_DIR, output_path=None):
    input_dir = Path(input_dir)

    if output_path is None:
        output_path = PROCESSED_DATA_DIR / "features.csv"

    output_path = Path(output_path)

    recording_files = sorted(input_dir.glob("*.jsonl"))

    if not recording_files:
        print(f"No JSONL recordings found in: {input_dir}")
        return

    all_rows = []
    reports = []

    for recording_path in recording_files:
        print(f"\nProcessing: {recording_path.name}")

        try:
            rows, report = process_recording(recording_path)
            all_rows.extend(rows)
            reports.append(report)

            print(f"Accepted windows: {report['accepted_windows']}")
            print(f"Rejected windows: {report['rejected_windows']}")
            print(
                "Incomplete tail samples: "
                f"{report['incomplete_tail_samples']}"
            )

        except (ValueError, KeyError, OSError, json.JSONDecodeError) as error:
            print(f"SKIPPED: {error}")

    if not all_rows:
        print("\nNo valid windows found. Dataset was not created.")
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)

    dataframe = pd.DataFrame(all_rows)
    dataframe.to_csv(output_path, index=False)

    print("\n========== DATASET SUMMARY ==========")
    print(f"Recordings found: {len(recording_files)}")
    print(f"Recordings processed: {len(reports)}")
    print(f"Total windows: {len(dataframe)}")
    print(f"Total features: {len(feature_names())}")
    print(f"CSV columns: {len(dataframe.columns)}")
    print(f"Labels: {sorted(dataframe['label'].unique().tolist())}")
    print(f"Saved dataset: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Convert raw SignBridge recordings into ML features."
    )

    parser.add_argument(
        "--input-dir",
        type=Path,
        default=RAW_DATA_DIR,
        help="Directory containing JSONL recordings.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=PROCESSED_DATA_DIR / "features.csv",
        help="Output CSV path.",
    )

    args = parser.parse_args()

    build_dataset(
        input_dir=args.input_dir,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
