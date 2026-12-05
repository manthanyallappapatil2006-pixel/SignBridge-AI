import argparse
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import serial

from ml.config import (
    RAW_DATA_DIR,
    SERIAL_BAUD_RATE,
    PROTOCOL_VERSION,
    ADC_RESOLUTION_BITS,
    ADC_MAX_COUNT,
    ADC_ATTENUATION,
)


def validate_packet(packet):
    """Validate one raw ESP32 JSON packet."""

    required = [
        "protocol_version",
        "timestamp_ms",
        "sequence",
        "flex_adc",
        "mpu6050_raw",
    ]

    for key in required:
        if key not in packet:
            raise ValueError(f"Missing field: {key}")

    if packet["protocol_version"] != PROTOCOL_VERSION:
        raise ValueError("Unsupported protocol version.")

    if len(packet["flex_adc"]) != 5:
        raise ValueError("Expected 5 flex sensor readings.")

    if len(packet["mpu6050_raw"]) != 6:
        raise ValueError("Expected 6 MPU6050 readings.")

    values = (
        packet["flex_adc"] + packet["mpu6050_raw"]
    )

    if not all(
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
        for v in values
    ):
        raise ValueError("Sensor readings must be finite numbers.")

    if not isinstance(packet["timestamp_ms"], int):
        raise ValueError("timestamp_ms must be an integer.")

    if not isinstance(packet["sequence"], int):
        raise ValueError("sequence must be an integer.")

    return True


def load_calibration(path):
    """Load participant/session flex calibration."""

    with open(path, "r", encoding="utf-8") as file:
        calibration = json.load(file)

    fingers = ["thumb", "index", "middle", "ring", "little"]

    for finger in fingers:
        if finger not in calibration:
            raise ValueError(f"Missing calibration for {finger}")

        values = calibration[finger]

        if "straight_adc" not in values or "bent_adc" not in values:
            raise ValueError(f"Missing endpoints for {finger}")

        if values["straight_adc"] == values["bent_adc"]:
            raise ValueError(f"Invalid calibration for {finger}")

    return calibration


def collect_recording(args):
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

    calibration = load_calibration(args.calibration)

    recording_id = datetime.now().strftime(
        "REC_%Y%m%d_%H%M%S"
    )

    data_path = RAW_DATA_DIR / f"{recording_id}.jsonl"
    metadata_path = RAW_DATA_DIR / f"{recording_id}.metadata.json"

    metadata = {
        "recording_id": recording_id,
        "participant_id": args.participant,
        "trial_id": args.trial,
        "gesture_label": args.label,
        "glove_id": args.glove,
        "protocol_version": PROTOCOL_VERSION,
        "sampling_rate_hz": 50,
        "accelerometer_range_g": 2,
        "gyroscope_range_dps": 250,
        "serial_baud_rate": SERIAL_BAUD_RATE,
        "calibration": calibration,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": args.duration,
        "adc_resolution_bits": ADC_RESOLUTION_BITS,
        "adc_max_count": ADC_MAX_COUNT,
        "adc_attenuation": ADC_ATTENUATION,
    }

    count = 0
    invalid_count = 0
    last_sequence = None
    last_timestamp = None

    print(f"Connecting to {args.port}...")

    with serial.Serial(
        args.port,
        SERIAL_BAUD_RATE,
        timeout=1,
    ) as connection:

        # Allow the ESP32 serial connection to initialize.
        time.sleep(2)
        connection.reset_input_buffer()

        print("Recording started. Press Ctrl+C to stop.")

        start_time = time.monotonic()

        with open(data_path, "w", encoding="utf-8") as output:

            try:
                while time.monotonic() - start_time < args.duration:
                    line = connection.readline()

                    if not line:
                        continue

                    try:
                        packet = json.loads(line.decode("utf-8").strip())
                        validate_packet(packet)

                        sequence = packet["sequence"]
                        timestamp = packet["timestamp_ms"]

                        if last_sequence is not None:
                            if sequence <= last_sequence:
                                raise ValueError(
                                    "Duplicate or out-of-order sequence."
                                )

                            if timestamp <= last_timestamp:
                                raise ValueError(
                                    "Duplicate or out-of-order timestamp."
                                )

                        output.write(json.dumps(packet) + "\n")
                        output.flush()

                        last_sequence = sequence
                        last_timestamp = timestamp
                        count += 1

                        if count % 50 == 0:
                            print(f"Valid packets saved: {count}")

                    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                        invalid_count += 1
                        continue

            except KeyboardInterrupt:
                print("\nRecording stopped by user.")

    metadata["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
    metadata["valid_packets"] = count
    metadata["invalid_packets"] = invalid_count

    with open(metadata_path, "w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=4)

    print("\nCollection complete.")
    print(f"Valid packets: {count}")
    print(f"Invalid packets: {invalid_count}")
    print(f"Raw data: {data_path}")
    print(f"Metadata: {metadata_path}")


def main():
    parser = argparse.ArgumentParser(
        description="SignBridge raw sensor data collector"
    )

    parser.add_argument("--port", required=True, help="Serial port, e.g. COM3")
    parser.add_argument("--participant", required=True)
    parser.add_argument("--trial", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--glove", required=True)
    parser.add_argument("--calibration", required=True)
    parser.add_argument("--duration", type=int, default=5)

    args = parser.parse_args()

    if args.duration <= 0:
        parser.error("--duration must be greater than zero")

    try:
        collect_recording(args)
    except (serial.SerialException, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Collection failed: {error}")


if __name__ == "__main__":
    main()
