import numpy as np

from ml.config import (
    ACCEL_SENSITIVITY,
    GYRO_SENSITIVITY,
    GRAVITY,
    DEG_TO_RAD,
    FLEX_CHANNELS,
)


def _validate_numeric_array(values, name):
    try:
        array = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must contain numeric values.") from exc

    if array.size == 0:
        raise ValueError(f"{name} cannot be empty.")

    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} contains NaN or infinite values.")

    return array


def convert_accelerometer(raw_accel):
    """
    Convert MPU6050 counts to m/s2.
    Assumes accelerometer range is +/-2g.
    """
    raw_accel = _validate_numeric_array(raw_accel, "raw_accel")

    if raw_accel.shape[-1] != 3:
        raise ValueError("Expected exactly 3 accelerometer channels.")

    return (raw_accel / ACCEL_SENSITIVITY) * GRAVITY


def convert_gyroscope(raw_gyro):
    """
    Convert MPU6050 counts to rad/s.
    Assumes gyroscope range is +/-250 degrees/second.
    """
    raw_gyro = _validate_numeric_array(raw_gyro, "raw_gyro")

    if raw_gyro.shape[-1] != 3:
        raise ValueError("Expected exactly 3 gyroscope channels.")

    return (raw_gyro / GYRO_SENSITIVITY) * DEG_TO_RAD


def normalize_flex(raw_flex, calibration):
    """
    Normalize five flex sensor readings to 0-1.

    Calibration format:
    {
        "thumb": {"straight_adc": 1000, "bent_adc": 2500},
        ...
    }
    """
    raw_flex = _validate_numeric_array(raw_flex, "raw_flex")

    if raw_flex.ndim < 1 or raw_flex.shape[-1] != len(FLEX_CHANNELS):
        raise ValueError("Expected exactly 5 flex sensor channels.")

    if not isinstance(calibration, dict):
        raise ValueError("Calibration must be a dictionary.")

    normalized = np.empty_like(raw_flex, dtype=float)

    for index, finger in enumerate(FLEX_CHANNELS):
        if finger not in calibration:
            raise ValueError(f"Missing calibration for {finger}")

        finger_calibration = calibration[finger]

        if not isinstance(finger_calibration, dict):
            raise ValueError(f"Invalid calibration structure for {finger}")

        if "straight_adc" not in finger_calibration or "bent_adc" not in finger_calibration:
            raise ValueError(f"Missing calibration endpoints for {finger}")

        try:
            straight = float(finger_calibration["straight_adc"])
            bent = float(finger_calibration["bent_adc"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Calibration for {finger} must be numeric.") from exc

        if not np.isfinite(straight) or not np.isfinite(bent):
            raise ValueError(f"Calibration for {finger} must be finite.")

        if straight == bent:
            raise ValueError(
                f"Invalid calibration for {finger}: endpoints are equal."
            )

        normalized[..., index] = (
            (raw_flex[..., index] - straight) / (bent - straight)
        )

    return np.clip(normalized, 0.0, 1.0)


def preprocess_sample(packet, calibration):
    """
    Process one raw sensor packet.

    Expected keys:
    flex_adc: 5 raw values
    mpu6050_raw: ax, ay, az, gx, gy, gz
    """
    if not isinstance(packet, dict):
        raise ValueError("Packet must be a dictionary.")

    if "flex_adc" not in packet or "mpu6050_raw" not in packet:
        raise ValueError("Packet is missing required sensor fields.")

    flex = _validate_numeric_array(packet["flex_adc"], "flex_adc")
    imu = _validate_numeric_array(packet["mpu6050_raw"], "mpu6050_raw")

    if flex.shape != (5,):
        raise ValueError("flex_adc must contain exactly 5 values.")

    if imu.shape != (6,):
        raise ValueError("mpu6050_raw must contain exactly 6 values.")

    flex_normalized = normalize_flex(flex, calibration)
    accel = convert_accelerometer(imu[:3])
    gyro = convert_gyroscope(imu[3:])

    result = np.concatenate([
        flex_normalized,
        accel,
        gyro
    ])

    if result.shape != (11,) or not np.all(np.isfinite(result)):
        raise ValueError("Processed sample is invalid.")

    return result


def preprocess_recording(packets, calibration):
    """
    Process a complete recording.
    Returns an array with 11 processed channels per sample.
    """
    if not isinstance(packets, (list, tuple)) or len(packets) == 0:
        raise ValueError("Recording must contain at least one packet.")

    processed = [
        preprocess_sample(packet, calibration)
        for packet in packets
    ]

    result = np.asarray(processed, dtype=float)

    if result.ndim != 2 or result.shape[1] != 11:
        raise ValueError("Processed recording must have exactly 11 channels.")

    if not np.all(np.isfinite(result)):
        raise ValueError("Processed recording contains invalid values.")

    return result
