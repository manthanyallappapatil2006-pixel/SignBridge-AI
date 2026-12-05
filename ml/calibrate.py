import argparse
import json
import time
from pathlib import Path

import numpy as np
import serial

from ml.config import SERIAL_BAUD_RATE, FLEX_CHANNELS


def capture_flex_readings(connection, duration):
    """Collect flex sensor readings for a fixed duration."""

    readings = []
    start_time = time.monotonic()
    invalid_packets = 0

    while time.monotonic() - start_time < duration:
        line = connection.readline()

        if not line:
            continue

        try:
            packet = json.loads(line.decode("utf-8").strip())

            flex = np.asarray(packet["flex_adc"], dtype=float)

            if flex.shape != (5,) or not np.isfinite(flex).all():
                invalid_packets += 1
                continue

            readings.append(flex)

        except (UnicodeDecodeError, json.JSONDecodeError, KeyError,
                TypeError, ValueError):
            invalid_packets += 1

    if len(readings) < 10:
        raise ValueError(
            f"Only {len(readings)} valid readings received. "
            "At least 10 are required. Check the ESP32 connection."
        )

    return np.asarray(readings), invalid_packets


def calculate_calibration(straight_readings, bent_readings):
    """Calculate median straight and bent ADC values for each finger."""

    calibration = {}

    straight_medians = np.median(straight_readings, axis=0)
    bent_medians = np.median(bent_readings, axis=0)

    for index, finger in enumerate(FLEX_CHANNELS):
        straight = float(straight_medians[index])
        bent = float(bent_medians[index])

        if np.isclose(straight, bent):
            raise ValueError(
                f"{finger}: straight and bent readings are too similar."
            )

        calibration[finger] = {
            "straight_adc": round(straight, 2),
            "bent_adc": round(bent, 2),
        }

    return calibration


def run_calibration(port, duration, output_path):
    print("\nSignBridge Flex Sensor Calibration")
    print("-----------------------------------")
    print(f"Serial port: {port}")
    print(f"Baud rate: {SERIAL_BAUD_RATE}")
    print(f"Capture duration per posture: {duration} seconds")

    with serial.Serial(
        port,
        SERIAL_BAUD_RATE,
        timeout=1,
    ) as connection:

        print("\nKeep all five fingers STRAIGHT.")
        input("Press Enter when ready...")

        connection.reset_input_buffer()
        print("Collecting straight readings...")

        straight, straight_invalid = capture_flex_readings(
            connection, duration
        )

        print(f"Collected {len(straight)} straight readings.")

        print("\nNow BEND all five fingers comfortably.")
        input("Press Enter when ready...")

        connection.reset_input_buffer()
        print("Collecting bent readings...")

        bent, bent_invalid = capture_flex_readings(
            connection, duration
        )

        print(f"Collected {len(bent)} bent readings.")

    calibration = calculate_calibration(straight, bent)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(calibration, file, indent=4)

    print("\nCalibration completed.")
    print(f"Invalid packets skipped: {straight_invalid + bent_invalid}")
    print(f"Calibration saved to: {output_path}")
    print("\nCalibration values:")

    for finger, values in calibration.items():
        print(
            f"{finger}: straight={values['straight_adc']}, "
            f"bent={values['bent_adc']}"
        )


def main():
    parser = argparse.ArgumentParser(
        description="Calibrate SignBridge flex sensors."
    )

    parser.add_argument(
        "--port",
        required=True,
        help="ESP32 serial port, for example COM3.",
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=3.0,
        help="Capture duration per posture in seconds.",
    )

    parser.add_argument(
        "--output",
        default="calibration.json",
        help="Output calibration JSON file.",
    )

    args = parser.parse_args()

    if args.duration <= 0:
        parser.error("--duration must be greater than zero.")

    try:
        run_calibration(args.port, args.duration, args.output)

    except (serial.SerialException, OSError, ValueError) as error:
        print(f"\nCalibration failed: {error}")


if __name__ == "__main__":
    main()
