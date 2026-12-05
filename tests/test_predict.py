import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from ml.predict import SignBridgePredictor
from ml.config import WINDOW_SIZE


class TestSignBridgePredictor(unittest.TestCase):

    def setUp(self):
        self.predictor = SignBridgePredictor.__new__(SignBridgePredictor)

        self.predictor.model = MagicMock()
        self.predictor.model.classes_ = np.array(["hello", "other"])
        self.predictor.classes = ["hello", "other"]
        self.predictor.threshold = 0.70

    @patch("ml.predict.preprocess_recording")
    @patch("ml.predict.extract_features")
    def test_accepts_confident_gesture(self, mock_features, mock_preprocess):
        mock_preprocess.return_value = np.zeros((WINDOW_SIZE, 11))
        mock_features.return_value = np.zeros(66)

        self.predictor.model.predict_proba.return_value = np.array([[0.90, 0.10]])

        packets = [{} for _ in range(WINDOW_SIZE)]

        result = self.predictor.predict_window(packets, {})

        self.assertEqual(result["gesture"], "hello")
        self.assertTrue(result["accepted"])

    @patch("ml.predict.preprocess_recording")
    @patch("ml.predict.extract_features")
    def test_rejects_low_confidence(self, mock_features, mock_preprocess):
        mock_preprocess.return_value = np.zeros((WINDOW_SIZE, 11))
        mock_features.return_value = np.zeros(66)

        self.predictor.model.predict_proba.return_value = np.array([[0.40, 0.60]])

        packets = [{} for _ in range(WINDOW_SIZE)]

        result = self.predictor.predict_window(packets, {})

        self.assertEqual(result["gesture"], "other")
        self.assertFalse(result["accepted"])

    @patch("ml.predict.preprocess_recording")
    @patch("ml.predict.extract_features")
    def test_rejects_other_even_with_high_confidence(
        self, mock_features, mock_preprocess
    ):
        mock_preprocess.return_value = np.zeros((WINDOW_SIZE, 11))
        mock_features.return_value = np.zeros(66)

        self.predictor.model.predict_proba.return_value = np.array([[0.05, 0.95]])

        packets = [{} for _ in range(WINDOW_SIZE)]

        result = self.predictor.predict_window(packets, {})

        self.assertEqual(result["gesture"], "other")
        self.assertFalse(result["accepted"])

    def test_rejects_incorrect_window_size(self):
        packets = [{} for _ in range(WINDOW_SIZE - 1)]

        with self.assertRaises(ValueError):
            self.predictor.predict_window(packets, {})

    @patch("ml.predict.preprocess_recording")
    @patch("ml.predict.extract_features")
    def test_rejects_non_finite_features(
        self, mock_features, mock_preprocess
    ):
        mock_preprocess.return_value = np.zeros((WINDOW_SIZE, 11))
        mock_features.return_value = np.full(66, np.nan)

        packets = [{} for _ in range(WINDOW_SIZE)]

        with self.assertRaises(ValueError):
            self.predictor.predict_window(packets, {})


if __name__ == "__main__":
    unittest.main()
