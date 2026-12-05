import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from ml.build_dataset import build_dataset


class TestBuildDataset(unittest.TestCase):

    def create_recording(self, directory, packet_count=200):
        recording_id = "REC_TEST_001"

        calibration = {
            finger: {
                "straight_adc": 1000,
                "bent_adc": 2000,
            }
            for finger in ["thumb", "index", "middle", "ring", "little"]
        }

        metadata = {
            "recording_id": recording_id,
            "participant_id": "P001",
            "trial_id": "T001",
            "gesture_label": "hello",
            "calibration": calibration,
        }

        metadata_path = directory / f"{recording_id}.metadata.json"

        with open(metadata_path, "w", encoding="utf-8") as file:
            json.dump(metadata, file)

        recording_path = directory / f"{recording_id}.jsonl"

        with open(recording_path, "w", encoding="utf-8") as file:
            for i in range(packet_count):
                packet = {
                    "timestamp_ms": i * 20,
                    "sequence": i,
                    "flex_adc": [
                        1000 + (i % 100),
                        1100 + (i % 100),
                        1200 + (i % 100),
                        1300 + (i % 100),
                        1400 + (i % 100),
                    ],
                    "mpu6050_raw": [
                        100, 200, 16384,
                        10, 20, 30,
                    ],
                }

                file.write(json.dumps(packet) + "\n")

        return recording_path

    def test_valid_recording_creates_feature_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)

            self.create_recording(directory, packet_count=200)

            output_path = directory / "features.csv"

            build_dataset(directory, output_path)

            self.assertTrue(output_path.exists())

            dataframe = pd.read_csv(output_path)

            self.assertEqual(len(dataframe), 2)
            self.assertEqual(len(dataframe.columns), 70)

            self.assertEqual(
                dataframe["label"].tolist(),
                ["hello", "hello"],
            )

            self.assertTrue(
                dataframe.select_dtypes(include="number")
                .notna()
                .all()
                .all()
            )

    def test_missing_metadata_does_not_create_dataset(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)

            recording_path = directory / "REC_MISSING.jsonl"
            recording_path.write_text(
                '{"timestamp_ms": 0, "sequence": 0}\n',
                encoding="utf-8",
            )

            output_path = directory / "features.csv"

            build_dataset(directory, output_path)

            self.assertFalse(output_path.exists())


if __name__ == "__main__":
    unittest.main()
