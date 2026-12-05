import unittest
import numpy as np

from ml.calibrate import calculate_calibration


class TestCalibration(unittest.TestCase):

    def test_calibration_median_values(self):
        straight = np.array([
            [1000, 1100, 1200, 1300, 1400],
            [1010, 1110, 1210, 1310, 1410],
            [990, 1090, 1190, 1290, 1390],
        ])

        bent = np.array([
            [2000, 2100, 2200, 2300, 2400],
            [2010, 2110, 2210, 2310, 2410],
            [1990, 2090, 2190, 2290, 2390],
        ])

        result = calculate_calibration(straight, bent)

        self.assertEqual(
            result["thumb"]["straight_adc"], 1000.0
        )
        self.assertEqual(
            result["thumb"]["bent_adc"], 2000.0
        )

        self.assertEqual(len(result), 5)

    def test_equal_readings_are_rejected(self):
        straight = np.ones((10, 5)) * 1000
        bent = np.ones((10, 5)) * 1000

        with self.assertRaises(ValueError):
            calculate_calibration(straight, bent)

    def test_all_fingers_have_calibration(self):
        straight = np.ones((10, 5)) * 1000
        bent = np.ones((10, 5)) * 2000

        result = calculate_calibration(straight, bent)

        expected_fingers = [
            "thumb", "index", "middle", "ring", "little"
        ]

        self.assertEqual(
            list(result.keys()), expected_fingers
        )

        for finger in expected_fingers:
            self.assertIn("straight_adc", result[finger])
            self.assertIn("bent_adc", result[finger])


if __name__ == "__main__":
    unittest.main()
