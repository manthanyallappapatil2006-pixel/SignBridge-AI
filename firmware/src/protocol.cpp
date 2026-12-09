#include "protocol.h"

void sendSensorPacket(const SensorPacket &packet) {
  Serial.print("{");

  Serial.print("\"protocol_version\":\"1.0\",");
  Serial.print("\"timestamp_ms\":");
  Serial.print(packet.timestamp_ms);

  Serial.print(",\"sequence\":");
  Serial.print(packet.sequence);

  Serial.print(",\"flex_adc\":[");
  for (int i = 0; i < 5; i++) {
    Serial.print(packet.flex_adc[i]);
    if (i < 4)
      Serial.print(",");
  }

#ifdef SIGNBRIDGE_FLEX_ONLY
  Serial.print("],\"sensor_mode\":\"flex_only\"");
#else
  Serial.print("],\"mpu6050_raw\":[");
  for (int i = 0; i < 6; i++) {
    Serial.print(packet.mpu6050_raw[i]);
    if (i < 5)
      Serial.print(",");
  }

  Serial.print("]");
#endif
#ifdef SIGNBRIDGE_SIM_MODE
  Serial.print(",\"data_source\":\"simulated\"");
#endif
  Serial.println("}");
}