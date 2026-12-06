import unittest

from sensor_stream import make_sensor_packet


class SensorStreamTests(unittest.TestCase):
    def test_packet_matches_raw_first_v1_schema_and_ranges(self):
        packet = make_sensor_packet(1200, 7)

        self.assertEqual(
            set(packet),
            {"protocol_version", "timestamp_ms", "sequence", "flex_adc", "mpu6050_raw"},
        )
        self.assertEqual(packet["protocol_version"], "1.0")
        self.assertEqual(packet["timestamp_ms"], 1200)
        self.assertEqual(packet["sequence"], 7)
        self.assertEqual(len(packet["flex_adc"]), 5)
        self.assertTrue(all(0 <= value <= 4095 for value in packet["flex_adc"]))
        self.assertEqual(len(packet["mpu6050_raw"]), 6)
        self.assertTrue(all(-32768 <= value <= 32767 for value in packet["mpu6050_raw"]))

    def test_sequence_changes_simulated_values_deterministically(self):
        self.assertNotEqual(make_sensor_packet(0, 0), make_sensor_packet(20, 1))


if __name__ == "__main__":
    unittest.main()