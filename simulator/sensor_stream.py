#!/usr/bin/env python3
"""Emit synthetic SignBridge raw-first v1.0 sensor JSONL."""

import argparse
import json
import sys
import time


SAMPLE_INTERVAL_MS = 20


def make_sensor_packet(timestamp_ms: int, sequence: int) -> dict[str, object]:
    flex_adc = [1200 + ((sequence * (index + 2)) % 600) for index in range(5)]
    mpu6050_raw = [
        (sequence * 7 % 201) - 100,
        (sequence * 5 % 161) - 80,
        16384,
        (sequence * 3 % 41) - 20,
        (sequence * 2 % 33) - 16,
        0,
    ]
    return {
        "protocol_version": "1.0",
        "timestamp_ms": timestamp_ms,
        "sequence": sequence,
        "flex_adc": flex_adc,
        "mpu6050_raw": mpu6050_raw,
        "data_source": "simulated",
    }


def emit_jsonl(value: dict[str, object]) -> None:
    print(json.dumps(value, separators=(",", ":")), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=50, help="frames to emit; 0 runs until interrupted")
    parser.add_argument("--interval-ms", type=int, default=SAMPLE_INTERVAL_MS)
    args = parser.parse_args()
    if args.count < 0 or args.interval_ms <= 0:
        parser.error("--count must be >= 0 and --interval-ms must be > 0")

    print("[SIMULATION MODE] Synthetic values only; no physical sensor validation.", file=sys.stderr)
    emit_jsonl({"status": "SignBridge firmware started"})

    sequence = 0
    start_time = time.monotonic()
    try:
        while args.count == 0 or sequence < args.count:
            timestamp_ms = sequence * args.interval_ms
            emit_jsonl(make_sensor_packet(timestamp_ms, sequence))
            sequence += 1
            deadline = start_time + sequence * args.interval_ms / 1000
            time.sleep(max(0, deadline - time.monotonic()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()