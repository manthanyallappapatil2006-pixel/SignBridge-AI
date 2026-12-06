import json
import unittest

from sensor_stream import make_sensor_packet

BAUD_RATE = 115200
SAMPLE_RATE_HZ = 50


class SensorStreamTests(unittest.TestCase):
    def test_packet_matches_raw_first_v1_schema_and_ranges(self):
        packet = make_sensor_packet(1200, 7)

        self.assertEqual(
            set(packet),
            {
                "protocol_version",
                "timestamp_ms",
                "sequence",
                "flex_adc",
                "mpu6050_raw",
                "data_source",
            },
        )
        self.assertEqual(packet["protocol_version"], "1.0")
        self.assertEqual(packet["timestamp_ms"], 1200)
        self.assertEqual(packet["sequence"], 7)
        self.assertEqual(packet["data_source"], "simulated")
        self.assertEqual(len(packet["flex_adc"]), 5)
        self.assertTrue(all(0 <= value <= 4095 for value in packet["flex_adc"]))
        self.assertEqual(len(packet["mpu6050_raw"]), 6)
        self.assertTrue(all(-32768 <= value <= 32767 for value in packet["mpu6050_raw"]))

    def test_every_generated_packet_carries_simulation_provenance(self):
        for sequence in range(25):
            packet = make_sensor_packet(sequence * 20, sequence)
            serialized = json.dumps(packet, separators=(",", ":"))
            self.assertEqual(json.loads(serialized)["data_source"], "simulated")

    def test_sequence_changes_simulated_values_deterministically(self):
        self.assertNotEqual(make_sensor_packet(0, 0), make_sensor_packet(20, 1))
        self.assertNotEqual(make_sensor_packet(1200, 7), make_sensor_packet(1220, 8))

    def test_serialized_simulated_packet_stays_within_uart_budget(self):
        packet = make_sensor_packet(2**32 - 1, 2**32 - 1)
        line = json.dumps(packet, separators=(",", ":")) + "\r\n"
        bytes_per_second = len(line.encode("utf-8")) * SAMPLE_RATE_HZ
        utilization_pct = 100.0 * bytes_per_second / (BAUD_RATE / 10.0)
        self.assertLessEqual(utilization_pct, 80.0)


if __name__ == "__main__":
    unittest.main()
