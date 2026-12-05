# SignBridge AI — Sensor Data Protocol

**Version:** 1.0  
**Architecture:** Raw-first (ML-side conversion)  
**Status:** Agreed ML/Firmware interface

## 1. Architecture

ESP32 sends raw sensor readings. The Python ML pipeline performs
sensor conversion, calibration, normalization and feature extraction.

Raw sensor data must always be preserved. Processed data must be stored
separately. Never overwrite raw recordings.

## 2. Sensors and Channel Order

The glove contains 11 sensor channels:

### Flex sensors (5)
Order:
1. Thumb
2. Index
3. Middle
4. Ring
5. Little

Values: Raw ESP32 ADC counts.

### MPU6050 (6)
Order:
1. ax — Accelerometer X
2. ay — Accelerometer Y
3. az — Accelerometer Z
4. gx — Gyroscope X
5. gy — Gyroscope Y
6. gz — Gyroscope Z

Values: Raw signed sensor counts.

## 3. Sampling Configuration

- Target sampling rate: 50 Hz
- Target interval: 20 ms
- Initial ML window: 2 seconds
- Expected samples per window: 100
- Initial window overlap: None

Each packet must include a timestamp and sequence number.
The ML pipeline must check missing, duplicate and out-of-order packets.
It must not silently assume that every window contains exactly
100 valid samples.

## 4. MPU6050 Configuration

Use fixed sensor ranges:

- Accelerometer: ±2g
- Gyroscope: ±250 degrees/second

The firmware must configure these ranges and keep them unchanged
during a recording session.

For this configuration, the ML pipeline uses:

### Accelerometer conversion

accel_m_s2 = raw_accel / 16384 * 9.80665

### Gyroscope conversion

gyro_rad_s = (raw_gyro / 131) * (pi / 180)

If the sensor ranges change, the recording metadata and conversion
configuration must also change.

## 5. Flex Sensor Calibration

Store raw ADC values.

For each finger, calibration metadata must contain:
- straight_adc
- bent_adc

Normalization formula:

normalized = (raw_adc - straight_adc) / (bent_adc - straight_adc)

Clip the result to the range 0.0 to 1.0.

This formula supports sensors whose ADC values increase or decrease
when bent. Do not assume all flex sensors have the same orientation.

Calibration must be associated with the participant, glove and
recording session. Preserve the calibration values used for every
recording.

## 6. JSON Lines Packet Format

ESP32 sends one JSON object per line.

Example packet:

{
  "protocol_version": "1.0",
  "timestamp_ms": 1200,
  "sequence": 0,
  "flex_adc": [1200, 1350, 1400, 1500, 1600],
  "mpu6050_raw": [120, -50, 16300, 10, -20, 5]
}

Array order must match Section 2.

The timestamp should be a monotonic ESP32 timestamp in milliseconds.
Sequence numbers should increase for each packet.

The example values are illustrative only, not real sensor recordings.

## 7. Recording Metadata

Each recording must have a separate metadata JSON file containing:

- recording_id
- participant_id (anonymous ID, not a real name)
- trial_id
- gesture_label
- glove_id
- protocol_version
- sampling_rate_hz
- flex calibration values for all five fingers
- accelerometer range
- gyroscope range
- ESP32 ADC resolution and attenuation configuration
- recording date/time
- preprocessing version, when applicable

Do not store personal identifying information in the dataset.

## 8. Data Storage

Raw recordings:
data/raw/

Processed recordings:
data/processed/

Each recording should retain its metadata sidecar.
Raw files must never be modified by preprocessing.

Do not commit private participant recordings to GitHub.

## 9. ML Preprocessing Rules

The same preprocessing implementation must be used for training
and real-time prediction.

Pipeline:

1. Read raw sensor packets.
2. Validate timestamps and sequence numbers.
3. Detect missing or invalid readings.
4. Convert accelerometer counts to m/s².
5. Convert gyroscope counts to rad/s.
6. Normalize flex readings using the recording's calibration.
7. Create 2-second windows.
8. Extract features for the ML model.

Never apply conversion or normalization twice.

## 10. Initial Feature Extraction

For each sensor channel, calculate:

- Mean
- Standard deviation
- Minimum
- Maximum
- Range
- Slope

The same feature extraction code must be used in training
and prediction.

## 11. Data Splitting and Evaluation

- Keep all windows from the same trial together.
- Prefer participant-wise train/test splitting.
- Do not randomly distribute windows from one recording
  across training and test sets.
- Evaluate using accuracy, macro F1-score and confusion matrix.
- Do not claim model accuracy before testing on genuine recordings.

## 12. Communication

- Transport: USB Serial initially
- Baud rate: 115200
- Format: JSON Lines
- One packet per line

Bluetooth can be integrated later without changing the
sensor data meaning or preprocessing pipeline.

## 13. Ownership

Firmware:
- Configure sensors and fixed MPU6050 ranges.
- Read raw sensor values.
- Send packets in the agreed JSON format.
- Include timestamps and sequence numbers.

ML:
- Preserve raw recordings.
- Perform conversion and calibration.
- Normalize and extract features.
- Train and evaluate models.
- Use identical preprocessing during inference.

Any change to packet structure, channel order, units or sensor
configuration must be reflected in a new protocol version.
