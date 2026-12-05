import unittest
import numpy as np

from ml.preprocess import (
    convert_accelerometer,
    convert_gyroscope,
    normalize_flex,
    preprocess_sample,
    preprocess_recording,
)

from ml.features import extract_features, feature_names
from ml.config import WINDOW_SIZE


class TestSignBridgePipeline(unittest.TestCase):

    def setUp(self):
        self.calibration = {
            "thumb": {"straight_adc": 1000, "bent_adc": 2000},
            "index": {"straight_adc": 1000, "bent_adc": 2000},
            "middle": {"straight_adc": 1000, "bent_adc": 2000},
            "ring": {"straight_adc": 1000, "bent_adc": 2000},
            "little": {"straight_adc": 1000, "bent_adc": 2000},
        }

        self.packet = {
            "flex_adc": [1000, 1200, 1400, 1600, 1800],
            "mpu6050_raw": [0, 0, 16384, 131, 0, 0],
        }

    def test_accelerometer_conversion(self):
        result = convert_accelerometer([0, 0, 16384])
        self.assertAlmostEqual(result[2], 9.80665, places=5)

    def test_gyroscope_conversion(self):
        result = convert_gyroscope([131, 0, 0])
        self.assertAlmostEqual(result[0], np.pi / 180, places=5)

    def test_flex_normalization(self):
        raw = [1000, 1500, 2000, 2500, 500]
        result = normalize_flex(raw, self.calibration)
        expected = [0.0, 0.5, 1.0, 1.0, 0.0]
        np.testing.assert_allclose(result, expected)

    def test_preprocess_recording_shape(self):
        packets = [self.packet.copy() for _ in range(WINDOW_SIZE)]
        result = preprocess_recording(packets, self.calibration)
        self.assertEqual(result.shape, (WINDOW_SIZE, 11))

    def test_feature_extraction(self):
        window = np.random.default_rng(42).random((WINDOW_SIZE, 11))
        result = extract_features(window)
        self.assertEqual(len(result), 66)
        self.assertEqual(len(feature_names()), 66)
        self.assertTrue(np.isfinite(result).all())

    def test_invalid_flex_calibration(self):
        calibration = dict(self.calibration)
        calibration["thumb"] = {
            "straight_adc": 1000,
            "bent_adc": 1000,
        }

        with self.assertRaises(ValueError):
            normalize_flex([1000, 1200, 1400, 1600, 1800], calibration)

    def test_rejects_nan_flex_reading(self):
        raw = [1000, 1200, np.nan, 1600, 1800]

        with self.assertRaises(ValueError):
            normalize_flex(raw, self.calibration)

    def test_rejects_infinite_accelerometer_reading(self):
        with self.assertRaises(ValueError):
            convert_accelerometer([0, np.inf, 16384])

    def test_rejects_wrong_gyroscope_channel_count(self):
        with self.assertRaises(ValueError):
            convert_gyroscope([131, 0])

    def test_rejects_missing_packet_field(self):
        packet = {"flex_adc": [1000, 1200, 1400, 1600, 1800]}

        with self.assertRaises(ValueError):
            preprocess_sample(packet, self.calibration)

    def test_rejects_wrong_flex_channel_count(self):
        packet = {
            "flex_adc": [1000, 1200, 1400, 1600],
            "mpu6050_raw": [0, 0, 16384, 131, 0, 0],
        }

        with self.assertRaises(ValueError):
            preprocess_sample(packet, self.calibration)

    def test_rejects_invalid_calibration_structure(self):
        with self.assertRaises(ValueError):
            normalize_flex(
                [1000, 1200, 1400, 1600, 1800],
                None,
            )

    def test_rejects_empty_recording(self):
        with self.assertRaises(ValueError):
            preprocess_recording([], self.calibration)

    def test_rejects_non_finite_imu_reading(self):
        packet = self.packet.copy()
        packet["mpu6050_raw"] = [0, 0, 16384, 131, np.nan, 0]

        with self.assertRaises(ValueError):
            preprocess_sample(packet, self.calibration)

    def test_rejects_non_numeric_calibration(self):
        calibration = dict(self.calibration)
        calibration["thumb"] = {
            "straight_adc": "invalid",
            "bent_adc": 2000,
        }

        with self.assertRaises(ValueError):
            normalize_flex(
                [1000, 1200, 1400, 1600, 1800],
                calibration,
            )


if __name__ == "__main__":
    unittest.main()
