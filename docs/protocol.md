# SignBridge AI — Shared Protocol

This document defines the initial interfaces shared by hardware, firmware, ML, backend, and mobile-app work. If an implementation needs to change an interface, discuss it with the affected members and update this file before merging.

## 1. Project scope

SignBridge AI is a limited-vocabulary Indian Sign Language (ISL) gesture-to-text-and-speech prototype. It is not an unrestricted ISL translator. Use genuine ISL references and recordings for the final vocabulary and evaluation. Do not present mock or simulated results as real sensor tests or model accuracy.

## 2. Sensor stream (initial shared contract)

- Sampling target: approximately 50 Hz.
- Window: 100 samples (approximately 2 seconds).
- Channels: five flex sensors, three accelerometer axes, and three gyroscope axes (11 channels total).
- Flex order: thumb, index, middle, ring, little finger.
- Normalized flex values: 0.0–1.0 after calibration.
- Accelerometer units: m/s².
- Gyroscope units: rad/s.
- USB serial: 115200 baud; one JSON object per line.

The firmware/ML members must agree on the exact JSON field names, timestamp representation, calibration ownership, and packet validation before live integration. Record the final field-level schema here before connecting real hardware.

## 3. Prediction event (backend to mobile app)

Initial example:

```json
{
  "event_id": 101,
  "gesture": "WATER",
  "confidence": 0.94,
  "text": "Water",
  "language": "en-IN"
}
```

- `event_id` uniquely identifies an accepted event and is used to prevent duplicate speech.
- `gesture` is the stable label from the agreed label map.
- `confidence` is a numeric confidence value from 0.0 to 1.0.
- `text` is the user-facing text for the accepted gesture.
- `language` is a supported speech locale, such as `en-IN` or `hi-IN`.
- Rejected/idle predictions must not trigger speech.
- The backend must apply the agreed confidence/stability checks before emitting an accepted event.

The final WebSocket message envelope, connection path, and error messages must be agreed between backend and mobile-app before integration.

## 4. Primary data flow

ISL gesture → glove sensors → ESP32 → USB serial → laptop preprocessing/classifier → accepted text event over local Wi-Fi → phone app → phone speaker.

BLE and direct mobile inference are optional extensions only after the primary path works.

## 5. Vocabulary and testing

Begin with 5–10 verified, sensor-distinguishable ISL signs plus idle/other. Confirm the selected signs with appropriate ISL references/knowledge. Use mock events only for software integration tests and label them clearly as mock data.
