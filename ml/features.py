
import numpy as np

from ml.config import (
    FLEX_CHANNELS,
    ACCEL_CHANNELS,
    GYRO_CHANNELS,
    FEATURES,
)

CHANNELS = FLEX_CHANNELS + ACCEL_CHANNELS + GYRO_CHANNELS


def extract_features(window, sampling_rate=50):
    """
    Extract statistical features from one sensor window.

    Input shape: (100, 11)
    Output: one-dimensional feature vector.

    For every channel:
    mean, std, min, max, range, slope
    """

    window = np.asarray(window, dtype=float)

    if window.ndim != 2:
        raise ValueError("Window must be a 2D array.")

    if window.shape[1] != len(CHANNELS):
        raise ValueError("Window must contain exactly 11 channels.")

    if window.shape[0] < 2:
        raise ValueError("Window must contain at least 2 samples.")

    if not np.isfinite(window).all():
        raise ValueError("Window contains NaN or infinite values.")

    time = np.arange(window.shape[0]) / sampling_rate

    feature_values = []

    for channel_index in range(window.shape[1]):
        signal = window[:, channel_index]

        mean = np.mean(signal)
        std = np.std(signal)
        minimum = np.min(signal)
        maximum = np.max(signal)
        value_range = maximum - minimum

        slope = np.polyfit(time, signal, 1)[0]

        feature_values.extend([
            mean,
            std,
            minimum,
            maximum,
            value_range,
            slope,
        ])

    return np.asarray(feature_values, dtype=float)


def feature_names():
    """
    Generate feature names in the same order as extraction.
    """

    names = []

    for channel in CHANNELS:
        for feature in FEATURES:
            names.append(f"{channel}_{feature}")

    return names
